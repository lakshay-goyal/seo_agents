"""Keyword evidence from deterministic third-party data (clients in seo_agents.external_service_clients.keyword_data_apis).

The LLM never invents metrics: every number in KeywordEvidence comes from here, with provenance.

Files, in reading order:
    keyword_data_aggregator.py                KeywordDataAggregator: keyword_research_protocols.ResearchToolkit over every available provider
    keyword_data_provider_factory.py          KeywordDataProviderFactory: builds the 5 provider clients from env
    keyword_enrichment_strategy_factory.py    KeywordEnrichmentStrategyFactory: the metric strategies in run order
    keyword_enrichment_strategies.py          DataForSeo- / GoogleAds- / SearchConsoleKeywordEnrichment strategies
    provider_response_readers.py              provenance, provider-failure and intent readers shared by the above
    derived_keyword_metrics.py                metrics computed from provider data (trend, click opportunity, SERP authority)
"""

from seo_agents.keyword_research.keyword_data_collection.keyword_data_aggregator import KeywordDataAggregator

__all__ = ['KeywordDataAggregator']
