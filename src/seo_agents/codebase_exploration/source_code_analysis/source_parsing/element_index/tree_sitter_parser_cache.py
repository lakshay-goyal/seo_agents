"""TreeSitterParserCache: one tree-sitter parser per language (TSX, TypeScript, JavaScript), built on first use.

Building a parser loads a grammar, so each one is built once per process and reused: PROCESS_TREE_SITTER_PARSER_CACHE
is the shared instance every JS/TS reader asks.
"""

from __future__ import annotations


class TreeSitterParserCache:
    """Parsers by language ('tsx', 'ts', 'js'); tree_sitter and the grammars are imported on the first request."""

    def __init__(self):
        self.parsers_by_language = {}

    def parser_for(self, language):
        """Cached tree-sitter parser for 'tsx', 'ts' or 'js'."""
        if language not in self.parsers_by_language:
            from tree_sitter import Language, Parser
            import tree_sitter_javascript
            import tree_sitter_typescript
            factory = {'tsx': tree_sitter_typescript.language_tsx, 'ts': tree_sitter_typescript.language_typescript,
                       'js': tree_sitter_javascript.language}[language]
            self.parsers_by_language[language] = Parser(Language(factory()))
        return self.parsers_by_language[language]


PROCESS_TREE_SITTER_PARSER_CACHE = TreeSitterParserCache()   # the one cache every parser user in this process shares
