"""Read side of the exploration output contract (seo_reports/), shared by keyword_research and seo_optimization.

Files, in reading order:
    exploration_reports_loader.py      ExplorationReportsLoader: seo_reports/ -> ExplorationReports (site_model/,
                                       exploration/, repo_context.json, keywords/keyword_map.json)
    page_field_accessors.py            page_title(), headings(), current_sections(), visible_strings(), ...: readers
                                       for one page record (a head value is a FIELD RECORD, read with
                                       shared/exploration_contract/page_field_record.py: field_value(), head_field(), ...)
    exploration_report_lookups.py      keyword_plan(), exploration_site(), route_record(), site_assets(), site_urls(),
                                       measured_site_origin(): lookups that need the whole ExplorationReports
    page_selection.py                  selectable(), select_page_ids(): the pages steps 4 and 5 work on
    page_context_builder.py            PageContextBuilder / build_page_context(): one per-page context dict from the JSON only
                                       (never source), assembled from the modules below
    canonical_origin.py                canonical_origin(), is_local_origin(), is_preview_origin(): the production origin
    brand_and_site_type_detection.py   brand_candidates(), profile_urls(), site_type_guess(); TITLE_SPLIT, LOGOISH
    page_link_records.py               link_records(), external_link_rows(), page_link_graph_fields(): one page's links
    site_page_status_map.py            site_pages(), page_record_has_noindex(), page_redirect_target(): every page's status by path
    heading_and_section_records.py     heading_records(), sections_with_flags(): headings/sections flagged data-driven
    keyword_plan_normalizer.py         normalize_keyword_plan(), keyword_research_meta(): keyword_map.json -> check shape
    page_brief_and_facts.py            page_brief(), numbered_page_facts(): writer-facing views of a built page context
    head_tag_recipes.py                framework head recipes (where title/meta/canonical live) for a page and its
                                       measured head scope (per-route / layout / shared-shell)
    hosting_platform_detection.py      detect_hosting_platform(): explicit fact > response headers > config files
    hosting_config_locations.py        where each host configures redirects, the 404 fallback and response headers
"""
