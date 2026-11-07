"""KeywordEnrichmentStrategyFactory: the metric enrichment strategies of KeywordDataAggregator.enrich(), in run order.

ENRICHMENT_STRATEGIES_IN_RUN_ORDER is the one place to add a metrics provider (Open/Closed): a new provider is a new
KeywordEnrichmentStrategy subclass plus one row here, not an edit of KeywordDataAggregator. The order matters:
Google Ads only fills search_volume / ads_competition / monthly_searches that DataForSEO left unknown, so DataForSEO
must run first.
"""

from __future__ import annotations

from seo_agents.keyword_research.keyword_data_collection.keyword_enrichment_strategies import (
    DataForSeoKeywordEnrichment, GoogleAdsKeywordEnrichment, SearchConsoleKeywordEnrichment,
)


class KeywordEnrichmentStrategyFactory:
    """Creates one enrichment strategy per configured provider client, in run order."""

    # (provider client keyword of KeywordDataAggregator, strategy class)
    ENRICHMENT_STRATEGIES_IN_RUN_ORDER = (
        ('dataforseo', DataForSeoKeywordEnrichment),
        ('google_ads', GoogleAdsKeywordEnrichment),
        ('search_console', SearchConsoleKeywordEnrichment),
    )

    def create_all_in_run_order(self, clients):
        """clients: {'dataforseo' | 'google_ads' | 'search_console': client or None} -> the strategies of the
        configured (truthy) clients, in run order; a missing client means its strategy is skipped."""
        return tuple(strategy_class(clients[client_name])
                     for client_name, strategy_class in self.ENRICHMENT_STRATEGIES_IN_RUN_ORDER
                     if clients[client_name])
