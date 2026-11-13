"""Builds the five keyword data provider clients from their credentials and settings, in a fixed order.

Every client reads its own credentials (utils/env_config.py: DATAFORSEO_*, GOOGLE_ADS_*, GSC_*) or switch
(utils/config.py: SEO_KEYWORD_AUTOCOMPLETE) and
reports `available` = False when they are missing; KeywordDataAggregator then skips it. All clients share one cached
HttpTransport. Google Trends has no credentials of its own: it runs through the DataForSEO client.
"""

from __future__ import annotations

from seo_agents.external_service_clients.keyword_data_apis.cached_http_transport import HttpTransport
from seo_agents.external_service_clients.keyword_data_apis.dataforseo_client import DataForSEOClient
from seo_agents.external_service_clients.keyword_data_apis.google_ads_keyword_planner_client import GoogleAdsKeywordPlannerClient
from seo_agents.external_service_clients.keyword_data_apis.google_autocomplete_questions_client import GoogleAutocompleteQuestionsClient
from seo_agents.external_service_clients.keyword_data_apis.google_search_console_client import GoogleSearchConsoleClient
from seo_agents.external_service_clients.keyword_data_apis.google_trends_client import GoogleTrendsClient


class KeywordDataProviderFactory:
    """Factory: create_all_from_env() -> {provider keyword argument of KeywordDataAggregator: client}.

    Order (also the order the clients are created in): dataforseo, google_ads, search_console, autocomplete, trends.
    """

    def __init__(self, transport: HttpTransport | None = None):
        self.transport = transport or HttpTransport.from_env()

    def create_all_from_env(self) -> dict:
        dataforseo = DataForSEOClient.from_env(self.transport)
        return {
            'dataforseo': dataforseo,
            'google_ads': GoogleAdsKeywordPlannerClient.from_env(self.transport),
            'search_console': GoogleSearchConsoleClient.from_env(self.transport),
            'autocomplete': GoogleAutocompleteQuestionsClient.from_env(self.transport),
            'trends': GoogleTrendsClient(dataforseo),
        }
