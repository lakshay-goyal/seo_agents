"""Partnerships and industry references: organisations the client already works with that could naturally reference it.

How it works (deterministic, from the client's own pages):
    1. Count the external domains the client's pages link to (TargetSiteProfile.outbound_domains): tools it uses,
       integrations, suppliers, associations, clients it showcases.
    2. Skip social networks, platforms and very large sites (they do not keep partner pages for everyone).
    3. Each remaining domain is a partnership prospect: vendors often publish customer stories, integration
       directories, partner or showcase pages. When a web search budget is left, look for such a page on the
       domain ('site:<domain> partners OR customers OR integrations').

Reciprocal "link to me and I'll link to you" deals are link spam ("excessive link exchanges"); the prospect is a
real relationship that is already visible on the client's site, and the outreach asks about an existing programme.
"""

from __future__ import annotations

from seo_agents.off_page_seo.off_page_domain_models import Evidence, EvidenceKind, OpportunityType
from seo_agents.off_page_seo.opportunity_discovery.base_opportunity_discovery_strategy import BaseOpportunityDiscoveryStrategy
from seo_agents.off_page_seo.site_intelligence.competitor_intelligence_collector import is_platform

LARGE_SITES = ('google.', 'microsoft.com', 'apple.com', 'amazon.', 'wikipedia.org', 'w3.org', 'mozilla.org', 'cloudflare.com',
               'gstatic.com', 'googleapis.com', 'jsdelivr.net', 'unpkg.com', 'fonts.', 'gravatar.com', 'schema.org',
               'creativecommons.org', 'vercel.app', 'netlify.app', 'github.io')
PARTNER_PAGE_SEARCHES = 3


class PartnershipReferenceStrategy(BaseOpportunityDiscoveryStrategy):
    name = 'partnership_reference'
    opportunity_type = OpportunityType.PARTNERSHIP

    def discover(self, profile, competitors, context):
        competitor_domains = {c.domain for c in competitors}
        candidates = [(domain, count) for domain, count in profile.outbound_domains.items()
                      if not is_platform(domain) and not any(s in domain for s in LARGE_SITES)
                      and domain not in competitor_domains and not self.is_own_or_known(domain, profile)]
        opportunities = []
        for position, (domain, count) in enumerate(candidates[:context.settings.max_prospects_per_strategy]):
            opportunity = self.new_opportunity(
                prospect_domain=domain, prospect_url=None, title=domain, context=context,
                rationale=(f'The client site already links to {domain} from {count} page(s): an existing relationship '
                           '(tool, integration, supplier, association). Ask whether they feature customers, '
                           'integrations or partners; never propose a link swap.'),
                evidence=[Evidence('exploration', EvidenceKind.CLIENT_SITE_FACT,
                                   f'client pages link to {domain} ({count} page(s))', data={'pages_linking': count})],
                details={'client_pages_linking': count, 'reference_text': domain.split('.')[0]})
            if position < PARTNER_PAGE_SEARCHES:
                for result in context.search(f'site:{domain} partners OR customers OR integrations OR showcase'):
                    if result.get('domain') == domain:
                        opportunity.prospect_url = result['url']
                        opportunity.title = result.get('title') or domain
                        opportunity.evidence.append(Evidence('web_search', EvidenceKind.OBSERVED,
                                                             'possible partner / customer / integration page',
                                                             url=result['url'], retrieved_at=result.get('retrieved_at')))
                        break
            opportunities.append(opportunity)
        return opportunities
