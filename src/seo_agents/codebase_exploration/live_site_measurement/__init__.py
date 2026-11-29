"""Live site measurement: get a served copy of the site and measure it like a crawler would (no model).

    site_build_and_serve/       SiteBuilderAndServer: site_url | pre-built HTML | install + build + serve | source-only,
                                one serving strategy class each, tried in order by SiteServingStrategyFactory
    http_probe.py               HttpProbe: stdlib HTTP baseline for one URL (status, headers, redirects, timing)
    http_probe_worker_pool.py   HttpProbeWorkerPool: reusable isolated `python -I` processes that run http_probe.py
    page_renderer.py            PageRenderer: raw HTML and Playwright-rendered DOM (desktop + mobile) per URL
    browser_web_vitals_probe.py in-page PerformanceObservers: LCP element, layout shifts + sources, long animation
                                frames, synthetic disclosure-widget clicks (input delay / processing / presentation)
    html_summarizer.py          HtmlSummarizer: one summary shape for raw HTML, rendered DOM or a built file
    lighthouse_audit.py         LighthouseAuditor: lab (Lighthouse CLI median of N runs, or PageSpeed Insights) + field
                                (CrUX API for the public production URL), per device
    lighthouse_report_parsing.py  parse_report(): Lighthouse 12 audits and 13 insights -> one compact record by topic
    link_checker.py             LinkChecker: status of internal links and a bounded sample of external ones
    live_site_probes.py         served-site probes: robots.txt, sitemaps, soft 404, trailing slash, headers
                                (served_file_state: SERVED_FILE_STATE_RULES_IN_PRIORITY_ORDER)
"""
