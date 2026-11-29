"""JSX / TSX / JS parser (tree-sitter): index one script source into element records, import refs and literal constants.

Covers React, Next, Remix, Gatsby, Solid, Preact and Qwik components, plus the <script> blocks of Vue/Svelte/Astro
single-file components. Reading order:

    jsx_tsx_parser.py        JsxTsxParser: pick the grammar, parse, collect constants, run the visitor
    jsx_element_visitor.py   JsxElementVisitor: the depth-first walk that emits records and refs with scope context
    jsx_node_reader.py       JsxNodeReader: attribute values, text runs, descendant text and `.map()` loop context
"""

from __future__ import annotations

from pathlib import PurePosixPath
import sys

from seo_agents.codebase_exploration.source_code_analysis.source_parsing.element_index.jsx_element_visitor import JsxElementVisitor
from seo_agents.codebase_exploration.source_code_analysis.source_parsing.element_index.script_literal_constants import collect_literal_constants
from seo_agents.codebase_exploration.source_code_analysis.source_parsing.element_index.script_source_positions import ScriptSourcePositions
from seo_agents.codebase_exploration.source_code_analysis.source_parsing.element_index.tree_sitter_parser_cache import PROCESS_TREE_SITTER_PARSER_CACHE


JSX_SUFFIXES = {'.jsx', '.tsx', '.js', '.mjs', '.cjs'}
TS_SUFFIXES = {'.ts', '.mts', '.cts'}
MIN_RECURSION_LIMIT = 20000


class JsxTsxParser:
    """Parses one JS/TS(X) source with tree-sitter and indexes it with a visitor (JsxElementVisitor by default).

    parser_cache   where tree-sitter parsers come from (default: PROCESS_TREE_SITTER_PARSER_CACHE, shared by the process)
    visitor_class  the tree walker, built per parse as visitor_class(file, positions, sink, refs)
                   (default: JsxElementVisitor)"""

    def __init__(self, parser_cache=None, visitor_class=None):
        self.parser_cache = parser_cache if parser_cache is not None else PROCESS_TREE_SITTER_PARSER_CACHE
        self.visitor_class = visitor_class if visitor_class is not None else JsxElementVisitor

    def parse(self, file, source, sink, refs, *, language=None, line_offset=0, consts=None):
        """JSX elements + imports from a JS/TS(X) source into `sink` / `refs`. Returns the parse-error flag.

        Besides elements it records exact value spans (attribute values, text runs), loop context
        (`.map()` callbacks -> `in_loop` + `loop`), conditional context (ternary / `&&` -> `conditional`
        + `condition`), and, when `consts` is given, literal `const` declarations and i18n namespaces
        (`useTranslations('Hero')`) for the data-flow pass in `build_element_index`.
        """
        suffix = PurePosixPath(file).suffix.lower()
        language = language or ('tsx' if suffix == '.tsx' else 'ts' if suffix in TS_SUFFIXES else 'js')
        data = source.encode()
        root = self.parser_cache.parser_for(language).parse(data).root_node
        positions = ScriptSourcePositions(data, line_offset)

        if consts is not None:
            collect_literal_constants(positions, root, consts)

        visitor = self.visitor_class(file, positions, sink, refs)
        limit = sys.getrecursionlimit()
        sys.setrecursionlimit(max(limit, MIN_RECURSION_LIMIT))
        try:
            visitor.visit(root, None, {})
        finally:
            sys.setrecursionlimit(limit)
        return root.has_error
