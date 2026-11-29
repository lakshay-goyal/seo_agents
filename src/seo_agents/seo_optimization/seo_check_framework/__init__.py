"""The building blocks every SEO check shares.

Files, in reading order:
    base_seo_check.py        BaseSeoCheck: name / skill / seo_category / uses_model / depends_on + run(ctx, prior, writer);
                             check_result(): the dict every check returns
    page_context.py          PageContext: one page's facts + the earlier check results for it, and the questions the
                             checks ask (keywords, brand, page type, headers, site-wide items, where a change goes)
    seo_check_factory.py     SeoCheckFactory: registry grouped by category + CHECK_RUN_ORDER (the 21 checks, in order)
"""
