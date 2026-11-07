"""Competitor backlink gap: sites that link to competitors but not to the client (needs a backlink data provider).

How it works:
    1. For each of the top competitors (search and business), ask the provider for referring domains that link to
       that competitor but NOT to the client domain (DataForSEO backlinks/domain_intersection, exclude_targets).
    2. Count for every referring domain how many competitors it links to. A site that links to two or three of them
       covers the topic regularly and is the strongest gap prospect.
    3. For the best prospects, look up the actual linking page (backlinks/backlinks filtered by domain_from) so the
       opportunity names a concrete page, the anchor text and whether the link is followed.

A gap is a hint, not a promise: the publisher linked to a competitor for a reason (a better resource, a partnership,
an advertisement). Evaluation and matching decide whether the client has something comparable to offer.

Without provider credentials nothing is guessed: the strategy records the source as unavailable and returns [].
"""

from __future__ import annotations

from collections import defaultdict

from seo_agents.off_page_seo.off_page_domain_models import CompetitorKind, Evidence, EvidenceKind, OpportunityType
from seo_agents.off_page_seo.opportunity_discovery.base_opportunity_discovery_strategy import BaseOpportunityDiscoveryStrategy
from seo_agents.shared.errors.error_reporting import describe_error

COMPETITORS_QUERIED = 3
PAGE_LOOKUPS = 10


class CompetitorBacklinkGapStrategy(BaseOpportunityDiscoveryStrategy):
    name = 'competitor_backlink_gap'
    opportunity_type = OpportunityType.COMPETITOR_BACKLINK_GAP

    def discover(self, profile, competitors, context):
        backlinks = context.backlinks
        if backlinks is None or not getattr(backlinks, 'available', False):
            context.mark_unavailable(self.name, 'needs a backlink data provider (DATAFORSEO_LOGIN / DATAFORSEO_PASSWORD '
                                                'with a Backlinks API subscription); no gap data was guessed')
            return []
        targets = [c.domain for c in competitors if {CompetitorKind.SEARCH, CompetitorKind.BUSINESS} & set(c.kinds)]
        targets = targets[:COMPETITORS_QUERIED]
        if not targets or not profile.domain:
            context.mark_unavailable(self.name, 'no competitor domains (or no client domain) to compare against')
            return []
        linked_competitors, metrics = defaultdict(list), defaultdict(dict)
        for competitor in targets:
            try:
                rows = backlinks.domain_intersection([competitor], profile.domain, limit=100)
            except Exception as error:  # noqa: BLE001 - provider failure: recorded, never invented
                context.mark_unavailable(self.name, describe_error(error, 160))
                return []
            for row in rows:
                domain = row.get('referring_domain')
                if not domain or self.is_own_or_known(domain, profile) or domain in targets:
                    continue
                linked_competitors[domain].append(competitor)
                metrics[domain][competitor] = (row.get('per_target') or {}).get(competitor) or {}
        retrieved_at = context.now()
        ranked = sorted(linked_competitors, key=lambda d: (-len(linked_competitors[d]),
                                                           -max((m.get('rank') or 0) for m in metrics[d].values()), d))
        opportunities = []
        for position, domain in enumerate(ranked[:context.settings.max_prospects_per_strategy]):
            per_target = metrics[domain]
            spam_scores = [m.get('backlinks_spam_score') for m in per_target.values() if m.get('backlinks_spam_score') is not None]
            ranks = [m.get('rank') for m in per_target.values() if m.get('rank') is not None]
            evidence = [Evidence('dataforseo_backlinks', EvidenceKind.THIRD_PARTY_ESTIMATE,
                                 f'{domain} links to {competitor} ({m.get("backlinks")} backlinks), not to {profile.domain}',
                                 retrieved_at=retrieved_at, data=m) for competitor, m in per_target.items()]
            opportunity = self.new_opportunity(
                prospect_domain=domain, context=context,
                rationale=(f'Links to {len(linked_competitors[domain])} competitor(s) '
                           f'({", ".join(linked_competitors[domain])}) but not to {profile.domain}: it already '
                           'references this topic and may reference a comparable or better resource.'),
                evidence=evidence, details={'links_to_competitors': linked_competitors[domain]})
            opportunity.provider_metrics = {'domain_rank': max(ranks) if ranks else None,
                                            'backlinks_spam_score': max(spam_scores) if spam_scores else None,
                                            'source': 'dataforseo_backlinks', 'retrieved_at': retrieved_at}
            if position < PAGE_LOOKUPS:
                self.add_linking_page(opportunity, linked_competitors[domain][0], domain, context)
            opportunities.append(opportunity)
        return opportunities

    def add_linking_page(self, opportunity, competitor, domain, context):
        try:
            rows = context.backlinks.backlinks(competitor, limit=3, referring_domain=domain)
        except Exception as error:  # noqa: BLE001 - optional lookup
            context.errors.append(self.name + ': linking page lookup failed: ' + describe_error(error, 120))
            return
        row = next((r for r in rows if r.get('url_from')), None)
        if not row:
            return
        opportunity.prospect_url = row['url_from']
        opportunity.title = row.get('page_from_title')
        opportunity.details.update({'competitor_link_target': row.get('url_to'), 'competitor_anchor': row.get('anchor'),
                                    'competitor_link_dofollow': row.get('dofollow'),
                                    'competitor_link_attributes': row.get('attributes') or [],
                                    'reference_text': ' '.join(filter(None, [row.get('page_from_title'), row.get('anchor')]))})
        opportunity.evidence.append(Evidence('dataforseo_backlinks', EvidenceKind.THIRD_PARTY_ESTIMATE,
                                             f'{row["url_from"]} links to {row.get("url_to")} with anchor "{row.get("anchor")}" '
                                             f'({"dofollow" if row.get("dofollow") else "nofollow/qualified"})',
                                             url=row['url_from'], retrieved_at=context.now(), data=row))
        if row.get('backlink_spam_score') is not None:
            opportunity.provider_metrics['backlink_spam_score'] = row.get('backlink_spam_score')
