"""StartTagEndScanner: find the `>` that ends an HTML / JSX start tag, skipping quoted values and `{...}` expressions."""

from __future__ import annotations

from seo_agents.codebase_exploration.source_code_analysis.source_text_scanning.source_text_cursor import QUOTE_CHARACTERS, SourceTextCursor


class StartTagEndScanner:
    """Scans a start tag from `start` (anywhere inside it) to the `>` that closes it.

    A `>` inside a quoted attribute value or inside a `{...}` expression (`onClick={() => a > b}`) does not end the
    tag. Its two callers read tags in two slightly different ways, kept as they were:

        backslash_escapes          a backslash in a quoted value escapes the next character (route discovery reads
                                   JSX `<Route>` tags) - or is an ordinary character (edit insertion points)
        brace_depth_floor_at_zero  a stray `}` cannot lower the brace depth below zero (route discovery) - or it can,
                                   and `>` then ends the tag while the depth is zero or below (edit insertion points)
    """

    def __init__(self, text, start, end=None, *, backslash_escapes, brace_depth_floor_at_zero):
        self.cursor = SourceTextCursor(text, start, end)
        self.backslash_escapes = backslash_escapes
        self.brace_depth_floor_at_zero = brace_depth_floor_at_zero
        self.brace_depth = 0

    def index_after_tag_end(self):
        """Index just past the `>` that ends the tag; None when the scan reaches the end first."""
        cursor = self.cursor
        while cursor.has_more():
            char = cursor.current()
            if char in QUOTE_CHARACTERS:
                cursor.skip_string_literal(backslash_escapes=self.backslash_escapes)
                continue
            cursor.advance()
            if char == '{':
                self.brace_depth += 1
            elif char == '}':
                self._close_brace()
            elif char == '>' and self.brace_depth <= 0:
                return cursor.position
        return None

    def _close_brace(self):
        self.brace_depth -= 1
        if self.brace_depth_floor_at_zero:
            self.brace_depth = max(0, self.brace_depth)
