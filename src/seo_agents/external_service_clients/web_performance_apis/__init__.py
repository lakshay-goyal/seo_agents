"""HTTP clients for Web Vitals data sources (used by codebase_exploration/live_site_measurement/lighthouse_audit.py).

Files, in reading order:
    provider_failure_classification.py  failure_record(): ProviderError -> {status, reason, error} (quota, bad URL, ...)
    chrome_ux_report_client.py          ChromeUxReportClient: CrUX API (28-day real-user p75 per URL / origin and
                                        device) + CrUX History API (weekly trend). CRUX_API_KEY (or PAGESPEED_API_KEY)
    pagespeed_insights_client.py        PageSpeedInsightsClient: one Lighthouse run on Google's servers for a PUBLIC
                                        URL (PAGESPEED_API_KEY). Its CrUX block is not used: Google is removing CrUX
                                        data from this API, so field data always comes from ChromeUxReportClient.

Search Console's Core Web Vitals report has no public API (the Search Console API covers search analytics, URL
inspection and sitemaps only), so no client pretends to read it.
"""
