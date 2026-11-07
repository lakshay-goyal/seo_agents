"""Broken-link building: a relevant publisher page links to a resource that no longer exists; the client may have a
genuine replacement.

Two sources, both validated on the live page before anything is suggested:

    provider   (needs DataForSEO Backlinks) backlinks whose destination on a COMPETITOR answers 4xx: the publisher
               still points to a dead competitor page.
    keyless    the resource pages found by resource_page_strategy.py: every outbound link to another site is
               status-checked (HEAD, then GET when HEAD is refused). 404 / 410 = broken. 401/403/429 and network
               errors are NOT treated as broken (the target may just block bots).

Validation of each candidate:
    - the publisher page is fetched now and must still contain the link to the dead URL (else it was fixed already);
    - the dead URL is re-checked and must still answer 404 / 410;
    - the anchor text and the text around the link become `reference_text`: the matcher compares it with the client's
      pages. A replacement is only suggested when a client page covers the same subject; otherwise the opportunity
      becomes "requires new content research" (create something that truly replaces the lost resource), never an
      unrelated page.
"""

from __future__ import annotations

import re

from seo_agents.off_page_seo.off_page_domain_models import Evidence, EvidenceKind, OpportunityType
from seo_agents.off_page_seo.opportunity_discovery.base_opportunity_discovery_strategy import BaseOpportunityDiscoveryStrategy
from seo_agents.off_page_seo.publisher_inspection.publisher_page_signals import host_of, publisher_page_signals
from seo_agents.shared.errors.error_reporting import describe_error

BROKEN_STATUSES = {404, 410}
SENTENCE_END = re.compile(r'(?<=[.!?])\s+')


def sentence_around(context, anchor):
    """The sentence of `context` that holds the anchor: what the dead link was about, without the neighbouring
    paragraphs (which describe the publisher page, not the lost resource)."""
    for sentence in SENTENCE_END.split(context or ''):
        if anchor and anchor in sentence:
            return sentence.strip()
    return anchor or ''
COMPETITORS_QUERIED = 2
LINKS_CHECKED_PER_PAGE = 30
BROKEN_LINKS_PER_PAGE = 3       # one publisher page is one conversation, not a list of tickets


class BrokenLinkBuildingStrategy(BaseOpportunityDiscoveryStrategy):
    name = 'broken_link_building'
    opportunity_type = OpportunityType.BROKEN_LINK

    def discover(self, profile, competitors, context):
        candidates = self.provider_candidates(profile, competitors, context) + self.keyless_candidates(profile, context)
        opportunities, seen = [], set()
        for candidate in candidates:
            key = (candidate['page_url'], candidate['broken_url'])
            if key in seen:
                continue
            seen.add(key)
            opportunity = self.validate(candidate, profile, context)
            if opportunity is not None:
                opportunities.append(opportunity)
            if len(opportunities) >= context.settings.max_prospects_per_strategy:
                break
        return opportunities

    # ---------------------------------------------------------------- candidate sources
    def provider_candidates(self, profile, competitors, context):
        backlinks = context.backlinks
        if backlinks is None or not getattr(backlinks, 'available', False):
            context.mark_unavailable(self.name + ':provider', 'competitor broken backlinks need DataForSEO Backlinks; '
                                                              'only the keyless resource-page check ran')
            return []
        out = []
        for competitor in [c.domain for c in competitors][:COMPETITORS_QUERIED]:
            try:
                rows = backlinks.backlinks(competitor, limit=20, only_broken_targets=True)
            except Exception as error:  # noqa: BLE001 - provider failure: recorded, never invented
                context.mark_unavailable(self.name + ':provider', describe_error(error, 160))
                return out
            for row in rows:
                if row.get('url_from') and row.get('url_to') and not self.is_own_or_known(host_of(row['url_from']), profile):
                    out.append({'page_url': row['url_from'], 'broken_url': row['url_to'], 'anchor': row.get('anchor'),
                                'source': 'dataforseo_backlinks', 'provider_row': row})
        return out

    def keyless_candidates(self, profile, context):
        out = []
        for page_url in context.extras.get('resource_pages') or []:
            page, document = context.fetch_document(page_url)
            if document is None:
                continue
            page_host = host_of(page.final_url or page_url)
            external = [l for l in document.links if host_of(l.href) and host_of(l.href) != page_host
                        and not self.is_own_or_known(host_of(l.href), profile)]
            found_on_page = 0
            for link in external[:LINKS_CHECKED_PER_PAGE]:
                if found_on_page >= BROKEN_LINKS_PER_PAGE:
                    break
                status = context.link_status(link.href)
                if status.get('status') in BROKEN_STATUSES:
                    found_on_page += 1
                    out.append({'page_url': page.final_url or page_url, 'broken_url': link.href, 'anchor': link.text,
                                'source': 'resource_page_link_check', 'first_status': status.get('status')})
        return out

    # ---------------------------------------------------------------- live validation
    def validate(self, candidate, profile, context):
        page, document = context.fetch_document(candidate['page_url'])
        if document is None:
            context.errors.append(self.name + ': could not re-read ' + candidate['page_url'] + ' (' + str(page.error) + ')')
            return None
        link = next((l for l in document.links if l.href.rstrip('/') == candidate['broken_url'].rstrip('/')), None)
        if link is None:
            return None   # the publisher already removed or fixed the link
        status = context.link_status(candidate['broken_url'])
        if status.get('status') not in BROKEN_STATUSES:
            return None   # alive again, or unknown (blocked / network): never claim it is broken
        signals = publisher_page_signals(document, page.final_url or candidate['page_url'], profile.domain)
        evidence = [self.page_observation_evidence(page, f'links to {candidate["broken_url"]} with anchor "{link.text}"'),
                    Evidence('link_status_check', EvidenceKind.OBSERVED,
                             f'{candidate["broken_url"]} answers HTTP {status["status"]}', url=candidate['broken_url'],
                             retrieved_at=context.now())]
        if candidate.get('provider_row'):
            evidence.append(Evidence('dataforseo_backlinks', EvidenceKind.THIRD_PARTY_ESTIMATE,
                                     'provider lists this as a backlink to a broken competitor URL',
                                     url=candidate['page_url'], retrieved_at=context.now(), data=candidate['provider_row']))
        opportunity = self.new_opportunity(
            prospect_url=page.final_url or candidate['page_url'], title=document.title, context=context,
            source=candidate['source'],
            rationale=(f'The page links to {candidate["broken_url"]} ("{link.text}"), which now answers HTTP '
                       f'{status["status"]}. Pointing out the dead link helps the publisher\'s readers; a client page '
                       'is suggested only if it genuinely replaces what the dead page offered.'),
            evidence=evidence,
            details={'broken_url': candidate['broken_url'], 'anchor': link.text,
                     'context': sentence_around(link.context, link.text), 'broken_status': status['status'],
                     'reference_text': ' '.join(filter(None, [link.text, sentence_around(link.context, link.text)]))})
        opportunity.page_text = document.text[:4000]
        opportunity.page_signals = signals
        return opportunity
