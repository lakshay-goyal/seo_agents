"""SEO signal collectors: 17 deterministic classes that turn the source snapshot into SEO evidence (no LLM calls).

Read in this order:
    base_seo_signal_collector.py     BaseSeoSignalCollector: name / seo_category / requires / run(index, results)
    seo_signal_collector_factory.py  SeoSignalCollectorFactory: registry grouped by SEO category + COLLECTOR_RUN_ORDER
    site_inventory_signals/          what the site is made of: project profile (stack, hosting), routes
    on_page_seo_signals/             what each page says: page inventory, keyword candidates, structured data
    technical_seo_signals/           crawl/render/index/speed: sitemap+robots, canonicals, rendering, performance,
                                     security headers, mobile parity, hreflang, AI-search readiness
    off_page_seo_signals/            presence beyond the page: shareability, brand entity, local business

Each collector's `name` is the key of its result in repo_context.json and must never change.
"""
