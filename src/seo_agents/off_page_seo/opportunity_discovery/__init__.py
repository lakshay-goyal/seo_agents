"""Discovery strategies (Strategy pattern), in run order (opportunity_discovery_strategy_factory.py).

    discovery_context.py                    DiscoveryContext: budgeted search / fetch / link checks, unavailable sources
    base_opportunity_discovery_strategy.py  BaseOpportunityDiscoveryStrategy
    competitor_backlink_gap_strategy.py     sites linking to competitors but not the client (backlink provider)
    resource_page_strategy.py               curated resource pages on the client's topics
    broken_link_building_strategy.py        dead outbound links on relevant pages, validated live
    unlinked_brand_mention_strategy.py      visible brand mentions without a link
    digital_pr_strategy.py                  linkable-asset inventory + data-driven publications
    guest_contribution_strategy.py          publications with contribution guidelines
    partnership_reference_strategy.py       organisations the client already links to
    business_citation_strategy.py           curated maps / business-profile / software review platforms (eligible only)
    community_distribution_strategy.py      curated communities for sharing a useful resource (manual)
    opportunity_discovery_strategy_factory.py  the registry
"""
