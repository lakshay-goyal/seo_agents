"""The building blocks every SEO check shares.

Files, in reading order:
    base_seo_check.py        BaseSeoCheck: name / skill / seo_category / uses_model / depends_on + run(ctx, prior, writer)
    seo_check_factory.py     SeoCheckFactory: registry grouped by category + CHECK_RUN_ORDER (the 21 checks, in order)
    check_result_shape.py          check_result(): the dict every check returns; strings_in() over a change value
    prior_check_result_readers.py  readers for earlier results: intent data, keywords, page plan, brand, site type
    page_type_classification.py    page_type(): PAGE_TYPE_RULES_IN_PRIORITY_ORDER (home / article / about / ...)
    page_context_readers.py        page_headers(), owns_site_items(), site_url_set(), numbers_allowed()
    check_change_targets.py        first_main_edit(), add_target(), platform_change(): where a change goes
"""
