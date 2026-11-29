"""Source lens: what each page declares in source, with an exact edit location per value (no live site needed).

Files in reading order:
    source_lens.py                  SourceLens tool + extract_source_lens(): build the context, then one page model per page
    source_lens_context.py          SourceLensContext: per-repo lookups (elements, i18n, named routes, site config) + page compositions
    page_value_extraction.py        extract_page(): head, headings, links, images, content blocks of one page (entry-scoped)
    page_expression_resolver.py     PageExpressionResolver: element text/attribute -> value + edit (literal, block, prop, i18n, ...)
    template_blocks.py              template block overrides (Django/Jinja/Twig/Blade/Hugo) along the composition
    head_field_extraction.py        head_fields(): title, description, canonical, robots, og/twitter, hreflang, JSON-LD
    js_metadata_literal_parser.py   tree-sitter parse of literal JS metadata objects (Next metadata, useSeoMeta, Remix meta)
    metadata_api_application.py     apply_metadata(): map those parsed objects onto head fields
    edit_insertion_points.py        add_location() / body_add_location(): where to ADD a missing head tag or body content
    element_tree_queries.py         literal_attr(), ancestor_tag(), inside_tag(): small questions about element records
    element_edit_references.py      edit_of() / instance_edit(): the edit reference of an element-index record (field
                                    records themselves: shared/exploration_contract/page_field_record.py)
"""
