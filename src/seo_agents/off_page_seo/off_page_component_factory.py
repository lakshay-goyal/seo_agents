"""OffPageComponentFactory: builds every collaborator of the off-page workflow from the environment (one method each).

    create_settings()          OffPageSettings (SEO_OFFPAGE_* budgets, thresholds, score weights)
    create_page_client()       PublicWebPageClient (robots-aware fetch + link status; SEO_OFFPAGE_FETCH=0 turns it off)
    create_web_search()        DataForSEO SERP when DataForSEO credentials exist, else the keyless DuckDuckGo HTML
                               search shared with the content studio; SEO_OFFPAGE_SEARCH=0 -> None (no searching)
    create_backlinks()         DataForSeoBacklinksClient (reports available=False without credentials)
    create_hunter()            HunterDomainSearchClient (available only with HUNTER_API_KEY)
    create_search_console()    GoogleSearchConsoleClient (GSC_*)
    create_analytics()         GoogleAnalyticsDataClient (GA4_*)
    create_llm_outreach_writer()  LlmOutreachDraftWriter when OPENROUTER_API_KEY is set and SEO_OFFPAGE_LLM_OUTREACH
                               is not '0'; else None (the template writer is used)
    create_strategies(only)    OpportunityDiscoveryStrategyFactory, in run order

Tests pass a fake factory (or fake components) so the suite never touches the network.
"""

from __future__ import annotations

import os

from seo_agents.external_service_clients.keyword_data_apis.cached_http_transport import HttpTransport
from seo_agents.external_service_clients.keyword_data_apis.provider_env_settings import provider_env_flag
from seo_agents.off_page_seo.off_page_seo_settings import OffPageSettings
from seo_agents.off_page_seo.opportunity_discovery.opportunity_discovery_strategy_factory import OpportunityDiscoveryStrategyFactory


class OffPageComponentFactory:
    def __init__(self, transport=None):
        self._transport = transport

    @property
    def transport(self):
        if self._transport is None:
            self._transport = HttpTransport.from_env()
        return self._transport

    def create_settings(self):
        return OffPageSettings.from_env()

    def create_page_client(self):
        from seo_agents.external_service_clients.off_page_data_apis.public_web_page_client import PublicWebPageClient
        return PublicWebPageClient()

    def create_web_search(self, market=None):
        if not provider_env_flag('SEO_OFFPAGE_SEARCH', True):
            return None
        from seo_agents.external_service_clients.keyword_data_apis.dataforseo_client import DataForSEOClient
        dataforseo = DataForSEOClient.from_env(self.transport)
        if dataforseo.available and os.getenv('SEO_OFFPAGE_SEARCH_PROVIDER', 'auto') != 'duckduckgo':
            from seo_agents.external_service_clients.off_page_data_apis.dataforseo_web_search import (DataForSeoWebSearch,
                                                                                                     SearchMarket)
            return DataForSeoWebSearch(dataforseo, market or SearchMarket())
        from seo_agents.seo_optimization.new_article_generation.duckduckgo_web_search import DuckDuckGoWebSearch
        return DuckDuckGoWebSearch()

    def create_backlinks(self):
        from seo_agents.external_service_clients.off_page_data_apis.dataforseo_backlinks_client import DataForSeoBacklinksClient
        return DataForSeoBacklinksClient.from_env(self.transport)

    def create_hunter(self):
        from seo_agents.external_service_clients.off_page_data_apis.hunter_domain_search_client import HunterDomainSearchClient
        return HunterDomainSearchClient.from_env(self.transport)

    def create_search_console(self):
        from seo_agents.external_service_clients.keyword_data_apis.google_search_console_client import GoogleSearchConsoleClient
        return GoogleSearchConsoleClient.from_env(self.transport)

    def create_analytics(self):
        from seo_agents.external_service_clients.off_page_data_apis.google_analytics_data_client import GoogleAnalyticsDataClient
        return GoogleAnalyticsDataClient.from_env(self.transport)

    def create_llm_outreach_writer(self):
        if not os.getenv('OPENROUTER_API_KEY') or not provider_env_flag('SEO_OFFPAGE_LLM_OUTREACH', True):
            return None
        from seo_agents.off_page_seo.outreach_preparation.llm_outreach_draft_writer import LlmOutreachDraftWriter
        return LlmOutreachDraftWriter()

    def create_strategies(self, only=None):
        return OpportunityDiscoveryStrategyFactory().create_all_in_run_order(only)
