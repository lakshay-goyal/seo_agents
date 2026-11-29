"""BalancedBracketScanner: find the bracket that closes the one a scan starts at, skipping string literals.

Used to cut one object / call / array out of JS, PHP or Python source (route adapters, structured data, template
brace masking, the deprecated JSX markup builder).
"""

from __future__ import annotations

from seo_agents.codebase_exploration.source_code_analysis.source_text_scanning.source_text_cursor import QUOTE_CHARACTERS, SourceTextCursor


class BalancedBracketScanner:
    """Scans from `start` and counts bracket depth until it is back to zero.

    open_brackets / close_brackets  the characters that raise / lower the depth (one pair such as '{' '}', or a
                                    mixed set such as '{[' '}]' where any opener matches any closer)
    end                             where the scan stops (default: the end of the text)
    skips_comments                  also skip `//` line comments (not the `//` of a URL) and `/* */` block comments

    String literals ('...', "...", `...`, backslash escapes honoured) are always skipped, so brackets inside them
    do not count.
    """

    def __init__(self, text, start, *, open_brackets='{', close_brackets='}', end=None, skips_comments=False):
        self.cursor = SourceTextCursor(text, start, end)
        self.open_brackets = open_brackets
        self.close_brackets = close_brackets
        self.skips_comments = skips_comments
        self.depth = 0

    def index_after_matching_close(self):
        """Index just past the closing bracket that brings the depth back to zero; None when the scan reaches the end
        first (`cursor.position` then says where it stopped)."""
        cursor = self.cursor
        while cursor.has_more():
            char = cursor.current()
            if char in QUOTE_CHARACTERS:
                cursor.skip_string_literal()
            elif self.skips_comments and cursor.at_line_comment():
                cursor.skip_line_comment()
            elif self.skips_comments and cursor.starts_with('/*'):
                cursor.skip_block_comment()
            elif char in self.open_brackets:
                self.depth += 1
                cursor.advance()
            elif char in self.close_brackets:
                self.depth -= 1
                cursor.advance()
                if self.depth == 0:
                    return cursor.position
            else:
                cursor.advance()
        return None
