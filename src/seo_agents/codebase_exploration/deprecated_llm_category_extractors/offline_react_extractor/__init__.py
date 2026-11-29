"""DEPRECATED static React/Next extractor used by the offline (no-model, mode='static') category extraction.

Files in reading order:
    static_inventory.py            pages() + inventory(): source-backed page inventory per route, one report per category
    static_route_discovery.py      routes(), source_files(): the routes to inventory (evaluated app, file routes, <Route>)
    jsx_import_resolution.py       import_map(), resolve_import_to_file_path(): relative / `@/` imports -> files
    jsx_literal_markup_builder.py  JsxLiteralMarkupBuilder: markup-only JSX (literal values inlined, expressions = gaps)
    jsx_page_inventory_parser.py   JsxPageInventoryParser: literal markup -> blocks, links, media, headings, metadata
    category_inventory_fields.py   CATEGORY_INVENTORY_RULES_IN_PRIORITY_ORDER: the fields each report category adds
    media_item_details.py          media_details(): asset file, probed size / dimensions, loading behaviour of one item
    media_asset_manifest.py        asset_manifest(): every repository media file and the pages that reference it
    react_source_evaluator/        bounded, allowlisted interpretation of React syntax (no JavaScript execution)
"""
