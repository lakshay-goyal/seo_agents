"""Element index: one framework-agnostic index of every element, data string, i18n entry and composition edge in a repo.

Start at element_index_builder.py (the pipeline), then read the parts in the order it calls them. Importers use the
specific module (e.g. `element_index_builder.build_element_index`, `page_composition.page_composition`); nothing is
re-exported here.

    element_index_builder.py            ElementIndexBuilder / build_element_index: per-file parsing, then the post-passes
    source_file_parser_factory.py       language_for(file) (LANGUAGE_RULES_IN_PRIORITY_ORDER) + SourceFileParserFactory: script / markdown / markup parser
    element_record_fields.py            shared record fields: element_id, span, norm_text, expression_facts, per-file limits
    line_map.py                         LineMap: character offset <-> (line, col)
    element_section_and_heading_inference.py  section_for / heading_level: page section and heading level of a record
    content_anchored_ids.py             anchor_ids: element IDs that survive inserted lines
    tree_sitter_parser_cache.py         TreeSitterParserCache (+ PROCESS_TREE_SITTER_PARSER_CACHE): cached TSX / TS / JS parsers
    script_source_positions.py          ScriptSourcePositions: tree-sitter byte offsets -> line / character-column spans
    script_literal_constants.py         literal `const` values and i18n namespaces of a JS/TS source (for data flow)
    jsx_tsx_parser.py                   JsxTsxParser: parse one JS/TS(X) source and run the element visitor on it
    jsx_element_visitor.py              JsxElementVisitor: the tree walk -> JSX element records, imports, loop / conditional scope
    jsx_node_reader.py                  JsxNodeReader: attribute values, text runs, descendant text, `.map()` loop context
    template_directive_masking.py       mask template directives ({{ }}, {% %}, <% %>, <?php ?>, Blade, Razor) offset-for-offset
    template_brace_masker.py            TemplateBraceMasker: mask balanced {...} expressions (Svelte / Astro / Angular)
    template_loop_directive_tracker.py  TemplateLoopDirectiveTracker: open template loops / blocks ({% for %}, {{range}}, ...)
    markup_indexer.py                   MarkupIndexer: element records from masked markup, with template loop context
    markup_language_parser.py           parse_markup (per-language masks + MarkupIndexer), script_blocks of SFCs
    markdown_parser.py                  parse_markdown: Markdown / MDX headings, links, images, paragraphs, front matter
    data_file_string_extractors.py      JSON / YAML (YamlScalarLineScanner) / TOML / PO string readers + DataFileStringExtractorFactory
    data_file_indexer.py                index_data_file: data-string records and i18n catalog entries
    template_composition_refs.py        template_refs: include / section / partial / layout references
    module_and_template_resolution.py   resolve imports (aliases) and template refs to files; link components
    element_value_source_resolver.py    ElementValueSourceResolver / resolve_element_value_sources: constants, loop data
                                        sources, namespaced i18n
    shared_element_marking.py           mark_shared: `shared` / `used_by` on layout-shell and multiply-used elements
    page_composition.py                 page_composition / layout_chain: the files that compose one page
"""
