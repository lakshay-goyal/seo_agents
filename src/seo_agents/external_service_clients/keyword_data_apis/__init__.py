"""HTTP clients for third-party keyword data: DataForSEO, Google Ads, Search Console, autocomplete, Google Trends.

Files, in reading order:
    cached_http_transport.py                  shared HTTP transport (cached via shared/workflow_support/json_file_cache.py),
                                              keyword_provider_cache_from_env(), ProviderError
    provider_env_settings.py                  provider_env_flag() / env_number(): SEO_KEYWORD_* switches and numbers
    google_oauth_token_refresher.py           refresh_access_token(): Google OAuth refresh token -> access token
    dataforseo_client.py                      DataForSEOClient: keyword / SERP endpoints
    google_ads_keyword_planner_client.py      GoogleAdsKeywordPlannerClient: Google Ads keyword planner metrics
    google_search_console_client.py           GoogleSearchConsoleClient: the site's own search queries
                                              (+ page_totals() for off-page measurement windows)
    google_autocomplete_questions_client.py   GoogleAutocompleteQuestionsClient: autocomplete question mining
    google_trends_client.py                   GoogleTrendsClient: relative interest via DataForSEO Google Trends
"""
