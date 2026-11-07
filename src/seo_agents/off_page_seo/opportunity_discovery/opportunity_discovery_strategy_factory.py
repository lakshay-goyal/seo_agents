"""OpportunityDiscoveryStrategyFactory: the one registry of discovery strategies, in run order.

Order matters in one place: ResourcePageStrategy runs before BrokenLinkBuildingStrategy, because the keyless
broken-link check scans the resource pages it found. The high-value strategies (competitor gap, broken links,
unlinked mentions) come first so they get the search and fetch budget first.

Add a strategy: one class in this folder + one row here. Disable some: SEO_OFFPAGE_STRATEGIES=name,name (or the CLI
--strategies flag) keeps only the named ones, still in this order.
"""

from __future__ import annotations

from seo_agents.off_page_seo.opportunity_discovery.broken_link_building_strategy import BrokenLinkBuildingStrategy
from seo_agents.off_page_seo.opportunity_discovery.business_citation_strategy import BusinessCitationStrategy
from seo_agents.off_page_seo.opportunity_discovery.community_distribution_strategy import CommunityDistributionStrategy
from seo_agents.off_page_seo.opportunity_discovery.competitor_backlink_gap_strategy import CompetitorBacklinkGapStrategy
from seo_agents.off_page_seo.opportunity_discovery.digital_pr_strategy import DigitalPrStrategy
from seo_agents.off_page_seo.opportunity_discovery.guest_contribution_strategy import GuestContributionStrategy
from seo_agents.off_page_seo.opportunity_discovery.partnership_reference_strategy import PartnershipReferenceStrategy
from seo_agents.off_page_seo.opportunity_discovery.resource_page_strategy import ResourcePageStrategy
from seo_agents.off_page_seo.opportunity_discovery.unlinked_brand_mention_strategy import UnlinkedBrandMentionStrategy


class OpportunityDiscoveryStrategyFactory:
    STRATEGIES_IN_RUN_ORDER = (
        CompetitorBacklinkGapStrategy,      # 'competitor_backlink_gap'   (needs a backlink provider)
        ResourcePageStrategy,               # 'resource_page'             (feeds the keyless broken-link check)
        BrokenLinkBuildingStrategy,         # 'broken_link_building'
        UnlinkedBrandMentionStrategy,       # 'unlinked_brand_mention'
        DigitalPrStrategy,                  # 'digital_pr'
        GuestContributionStrategy,          # 'guest_contribution'
        PartnershipReferenceStrategy,       # 'partnership_reference'
        BusinessCitationStrategy,           # 'business_citation'
        CommunityDistributionStrategy,      # 'community_distribution'
    )

    def names(self):
        return [cls.name for cls in self.STRATEGIES_IN_RUN_ORDER]

    def create_all_in_run_order(self, only=None):
        wanted = {n.strip() for n in (only or []) if n and n.strip()}
        unknown = wanted - set(self.names())
        if unknown:
            raise ValueError('unknown off-page strategies: ' + ', '.join(sorted(unknown)) + ' (known: '
                             + ', '.join(self.names()) + ')')
        return [cls() for cls in self.STRATEGIES_IN_RUN_ORDER if not wanted or cls.name in wanted]
