"""BusinessProfileNode ('business_profile'): outer graph step 2, one business profile for the whole site.

generator.profile_business() reads the site packet once. When it fails, a minimal profile is built from what the
exploration already knows (brand candidate, site type guess). Competitor domains given on the CLI are merged in.
"""

from __future__ import annotations

from dataclasses import replace

from seo_agents.keyword_research.keyword_domain_models import BusinessProfile
from seo_agents.keyword_research.keyword_text_normalization import host_without_www_or_none
from seo_agents.shared.errors.error_reporting import describe_error
from seo_agents.shared.workflow_support.step_logger import done, log, start


class BusinessProfileNode:
    """Node: one business profile for the whole site (+ CLI competitors)."""

    def __init__(self, components):
        """components: KeywordResearchComponents, gives the (lazily built) generator."""
        self.components = components

    def __call__(self, state):
        begun = start('keyword research: business profile')
        market, warnings = state['market'], list(state.get('warnings') or [])
        try:
            business = self.components.generator.profile_business(state['site_packet'], market)
        except Exception as error:  # noqa: BLE001 - fall back to what the exploration already knows
            log(f'keyword research: profile_business failed ({describe_error(error)}); using a minimal profile')
            warnings.append(f'business profile failed ({type(error).__name__}); minimal profile from the exploration used')
            packet = state['site_packet']
            business = BusinessProfile(brand=(packet.get('brand_candidates') or [packet.get('domain') or 'site'])[0],
                                       site_type=packet.get('site_type_guess') or 'other', offering='')
        competitors = list(business.competitors or [])
        for item in state.get('cli_competitors') or []:
            domain = host_without_www_or_none(item)
            if domain and domain not in competitors and domain != state.get('own_domain'):
                competitors.append(domain)
        business = replace(business, competitors=competitors, market=market)
        log(f'keyword research: business={business.brand!r} ({business.site_type}), competitors={competitors}')
        done('keyword research: business profile', begun)
        return {'business': business, 'warnings': warnings}
