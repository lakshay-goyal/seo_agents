"""Technical checks (seo_category 'technical'): how search engines fetch, render, index and trust the page.

Files, in run order:
    media_technical_check.py        6  'media_technical'  image width/height, lazy-loading, weight/format
    page_technical_basics_check.py  8  'technical'        canonical, robots, lang, viewport, soft 404, slug
    structured_data_check.py        9  'structured_data'  strict JSON-LD @id graph of what is visible
    link_hygiene_check.py           15 'link_hygiene'     rel, redirects, insecure links, orphans, depth
    indexability_check.py           16 'indexability'     robots directives, canonical edge cases, redirect chains
    hreflang_i18n_check.py          17 'hreflang_i18n'    hreflang + <html lang>
    security_check.py               18 'security'         HTTPS, HSTS, security headers, mixed content
    performance_check.py            19 'performance'      Core Web Vitals, Lighthouse opportunities, caching
    crawlability_check.py           20 'crawlability'     robots.txt rules, sitemap, host redirects, crawl errors

Shared helper (not a check):
    robots_txt_parsing.py           robots.txt parsers used by crawlability (diagnostics) and indexability (Allow/Disallow)
"""
