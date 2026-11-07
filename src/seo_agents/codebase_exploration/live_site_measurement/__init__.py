"""Live site measurement: get a served copy of the site and measure it like a crawler would (no model).

    site_build_and_serve/       SiteBuilderAndServer: site_url | pre-built HTML | install + build + serve | source-only,
                                one serving strategy class each, tried in order by SiteServingStrategyFactory
    http_probe.py               HttpProbe: stdlib HTTP baseline for one URL (status, headers, redirects, timing)
    page_renderer.py            PageRenderer: raw HTML and Playwright-rendered DOM (desktop + mobile) per URL
    html_summarizer.py          HtmlSummarizer: one summary shape for raw HTML, rendered DOM or a built file
    lighthouse_audit.py         LighthouseAuditor: Core Web Vitals via Lighthouse CLI or PageSpeed Insights + CrUX
    link_checker.py             LinkChecker: status of internal links and a bounded sample of external ones
    live_site_probes.py         served-site probes: robots.txt, sitemaps, soft 404, trailing slash, headers
                                (served_file_state: SERVED_FILE_STATE_RULES_IN_PRIORITY_ORDER)
"""
