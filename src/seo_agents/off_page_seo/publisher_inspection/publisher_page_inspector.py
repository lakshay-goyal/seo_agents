"""PublisherPageInspector: make sure every outreach prospect has been looked at before it is scored.

Some strategies already fetched the prospect page (resource pages, mentions, guest guidelines). Others only know a
domain or a provider row (competitor gap, partnerships). For those, the inspector fetches the linking page (or the
home page when no page is known), parses it and stores `page_text` + `page_signals` + an observation Evidence.

Manual-task types (business citations, community distribution) are curated platforms and are not fetched.
A page that cannot be fetched (robots.txt, 4xx, timeout) is recorded in `details['inspection_error']`: the
evaluator then has less data (lower confidence), it never treats the failure as proof of low quality.
"""

from __future__ import annotations

from seo_agents.off_page_seo.off_page_domain_models import OUTREACH_TYPES, Evidence, EvidenceKind
from seo_agents.off_page_seo.publisher_inspection.publisher_page_signals import publisher_page_signals


class PublisherPageInspector:
    """Tool: inspect(opportunity, context, own_domain) -> the same opportunity with page_text / page_signals."""

    def inspect(self, opportunity, context, own_domain):
        if opportunity.type not in OUTREACH_TYPES or opportunity.page_signals:
            return opportunity
        url = opportunity.prospect_url or ('https://' + opportunity.prospect_domain + '/')
        page, document = context.fetch_document(url)
        if document is None:
            opportunity.details['inspection_error'] = page.error or 'not fetched'
            return opportunity
        opportunity.page_text = document.text[:4000]
        opportunity.page_signals = publisher_page_signals(document, page.final_url or url, own_domain)
        opportunity.title = opportunity.title or document.title
        opportunity.details['inspected_url'] = page.final_url or url
        opportunity.evidence.append(Evidence('page_fetch', EvidenceKind.OBSERVED,
                                             f'page inspected: {document.word_count} words, '
                                             f'{opportunity.page_signals["external_link_count"]} external links',
                                             url=page.final_url or url, retrieved_at=page.fetched_at))
        if opportunity.page_signals.get('links_to_own_domain'):
            opportunity.details['already_links_to_client'] = True
        return opportunity
