"""HTTP clients for the off-page stage (seo_agents/off_page_seo). Every client is optional and reports `available`.

Files, in reading order:
    public_web_page_client.py          PublicWebPageClient: robots-aware, rate-limited page fetch + link status
                                       (keyless; the only client the stage needs to work at all)
    dataforseo_backlinks_client.py     DataForSeoBacklinksClient: link gap, backlink competitors, broken backlinks
                                       (DATAFORSEO_LOGIN / _PASSWORD + a Backlinks API subscription)
    hunter_domain_search_client.py     HunterDomainSearchClient: role-based publisher emails (HUNTER_API_KEY)
    google_analytics_data_client.py    GoogleAnalyticsDataClient: first-party referral sessions (GA4_PROPERTY_ID + OAuth)

Search Console page totals come from keyword_data_apis/google_search_console_client.py (page_totals). Search
Console's Links report has no API, so backlink discovery never relies on it.
"""
