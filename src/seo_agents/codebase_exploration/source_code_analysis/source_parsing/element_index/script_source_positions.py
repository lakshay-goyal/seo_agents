"""Source positions for one JS/TS source parsed by tree-sitter: byte offsets -> (line, character column) spans.

tree-sitter reports byte offsets; every lens reports character columns, so all JSX/TSX spans go through here.
"""

from __future__ import annotations

from bisect import bisect_right


class ScriptSourcePositions:
    """Line starts of one encoded script source, and span helpers over its tree-sitter nodes."""

    def __init__(self, data, line_offset=0):
        self.data, self.line_offset = data, line_offset
        self.line_starts = [0]
        position = data.find(b'\n')
        while position >= 0:
            self.line_starts.append(position + 1)
            position = data.find(b'\n', position + 1)

    def node_text(self, node):
        return self.data[node.start_byte:node.end_byte].decode('utf-8', 'replace')

    def line_and_column(self, offset):
        row = bisect_right(self.line_starts, offset) - 1
        return row + 1 + self.line_offset, len(self.data[self.line_starts[row]:offset].decode('utf-8', 'replace'))

    def span(self, start, end):
        line, col = self.line_and_column(start)
        end_line, end_col = self.line_and_column(max(start, end))
        return {'line': line, 'col': col, 'end_line': end_line, 'end_col': end_col}

    def node_start(self, node):
        # tree-sitter columns are byte offsets; report character columns like every other lens
        return self.line_and_column(node.start_byte)

    def inner_span(self, node):
        """Span of a string/template node without its quotes."""
        return self.span(node.start_byte + 1, node.end_byte - 1)


def has_template_substitution(node):
    """True for a template string with `${...}` parts."""
    return any(c.type == 'template_substitution' for c in node.named_children)
