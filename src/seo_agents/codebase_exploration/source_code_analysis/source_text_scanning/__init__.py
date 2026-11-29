"""Source text scanning: the character-level scanners that read JS / HTML / template source one step at a time.

Each scanner is a small class whose methods are the steps of its loop; all of them move a SourceTextCursor, which
knows how to skip string literals and comments. Read in this order:
    source_text_cursor.py                   SourceTextCursor: position, current character, advance, skip strings / comments
    balanced_bracket_scanner.py             BalancedBracketScanner: the bracket that closes the one a scan starts at
    start_tag_end_scanner.py                StartTagEndScanner: the `>` that ends an HTML / JSX start tag
    bracket_block_end_scanner.py            BracketBlockEndScanner: end of the statement / bracket block at an offset
                                            (SourceIndex.block_end)
    js_object_literal_to_json_converter.py  JsObjectLiteralToJsonConverter: JS object / array literal -> Python value

Scanners that belong to one consumer live next to it and reuse the cursor: TemplateBraceMasker
(source_parsing/element_index/template_brace_masker.py), RouteObjectTreeParser
(route_discovery/route_declaration_parsers/route_object_tree_parser.py) and JsxLiteralMarkupBuilder (deprecated offline React extractor).
"""
