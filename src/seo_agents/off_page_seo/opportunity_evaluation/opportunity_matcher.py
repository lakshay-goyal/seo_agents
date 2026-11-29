"""OpportunityMatcher: the client page that genuinely fits each opportunity (or none).

What is compared with each client page's topic text (title, primary/secondary keywords, headings):
    broken link        the dead link's anchor + surrounding text: the replacement must cover THAT subject
    unlinked mention   the mention's surrounding text (usually the home page or a product page wins)
    competitor gap     the linking page title + the anchor it used for the competitor
    resource / PR / guest   the prospect page title and headings
    partnership        the partner domain name (the pages that already reference it rank first)
    citation           always the home page (a listing points to the business itself)
    community          the asset chosen by the strategy

Linkable assets get a small bonus for digital PR and resource pages (journalists and curators cite resources, not
sales pages). The match similarity drives the decision: below `weak_match` there is no suitable page (new content
research), below `strong_match` the page exists but needs improving before it is pitched.
"""

from __future__ import annotations

from urllib.parse import urlsplit

from seo_agents.off_page_seo.off_page_domain_models import OpportunityType, PageMatch
from seo_agents.off_page_seo.opportunity_evaluation.topical_relevance import (shared_terms, term_count_similarity,
                                                                          topic_term_counts)

ASSET_BONUS = 0.05
ASSET_PREFERRED_TYPES = {OpportunityType.DIGITAL_PR, OpportunityType.RESOURCE_PAGE, OpportunityType.BROKEN_LINK}


def reference_text(opportunity):
    details = opportunity.details
    if opportunity.type == OpportunityType.BROKEN_LINK:
        return ' '.join(filter(None, [details.get('anchor'), details.get('context')]))
    return details.get('reference_text') or ' '.join(filter(None, [opportunity.title, (opportunity.page_text or '')[:1500]]))


def home_page(profile):
    """The page whose path is '/', else the first page."""
    return next((p for p in profile.pages if urlsplit(p.url).path in ('', '/')), profile.pages[0])


class OpportunityMatcher:
    """Tool: match(opportunity, profile) -> PageMatch."""

    def match(self, opportunity, profile):
        if not profile.pages:
            return PageMatch(None, None, 0.0, ['the client site has no pages in the exploration reports'])
        if opportunity.type == OpportunityType.BUSINESS_CITATION:
            page = home_page(profile)
            return PageMatch(page.page_id, page.url, 1.0, ['a business listing points to the home page'])
        if opportunity.type == OpportunityType.COMMUNITY_DISTRIBUTION and opportunity.details.get('asset_url'):
            page = next((p for p in profile.pages if p.url == opportunity.details['asset_url']), profile.pages[0])
            return PageMatch(page.page_id, page.url, 1.0, ['asset selected for sharing'])
        text = reference_text(opportunity)
        if not text.strip():
            return PageMatch(None, None, 0.0, ['nothing to compare: no anchor, title or page text'])
        text_terms = topic_term_counts(text)   # compared with every client page
        scored = []
        for page in profile.pages:
            similarity = term_count_similarity(text_terms, topic_term_counts(page.topic_text()))
            if opportunity.type in ASSET_PREFERRED_TYPES and page.is_linkable_asset and similarity > 0:
                similarity += ASSET_BONUS
            scored.append((round(min(1.0, similarity), 4), page))
        similarity, page = max(scored, key=lambda pair: (pair[0], pair[1].is_linkable_asset, -len(pair[1].url)))
        terms = shared_terms(text, page.topic_text())
        reasons = [f'best client page "{page.title or page.url}" (similarity {similarity})']
        if terms:
            reasons.append('shared terms: ' + ', '.join(terms))
        if page.is_linkable_asset:
            reasons.append('linkable asset: ' + '; '.join(page.asset_reasons))
        return PageMatch(page.page_id, page.url, similarity, reasons)
