"""LineMap: character offset <-> (1-based line, 0-based column) for one source text."""

from __future__ import annotations


class LineMap:
    """Line start offsets of a text, for converting between offsets and (line, col) positions."""

    def __init__(self, text):
        self.starts = [0]
        for index, char in enumerate(text):
            if char == '\n':
                self.starts.append(index + 1)

    def offset(self, line, col):
        """Character offset of (line, col); 0 for a line outside the text."""
        return self.starts[line - 1] + col if 0 < line <= len(self.starts) else 0

    def position(self, offset):
        """(1-based line, 0-based column) of a character offset."""
        from bisect import bisect_right
        line = bisect_right(self.starts, offset)
        return line, offset - self.starts[line - 1]
