"""BracketBlockEndScanner: where the statement or bracket block that starts at an offset ends (SourceIndex.block_end)."""

from __future__ import annotations

import re

from seo_agents.codebase_exploration.source_code_analysis.source_text_scanning.source_text_cursor import QUOTE_CHARACTERS, SourceTextCursor

OPENING_BRACKETS, CLOSING_BRACKETS = '([{', ')]}'
# `fn(): Type {` - a return type annotation between `)` and the function body.
RETURN_TYPE_THEN_BODY = re.compile(r':\s*[\w<>\[\]|. ,]+\s*\{')


class BracketBlockEndScanner:
    """End offset of the first balanced bracket block at/after `offset`, looking at most `max_chars` ahead.

    Steps, in the order the scan meets them:
        string literal / `//` comment   skipped (brackets inside do not count)
        opening bracket                 depth + 1; the block has started
        closing bracket                 depth - 1; back at zero ends the block - unless a `)` is followed by a
                                        function body (`fn(args) {`, `(args) => {`, `fn(): Type {`): then the scan
                                        goes on into the body
        `;` before any bracket          ends a plain statement
    Without an end inside the window the scan answers the window end.
    """

    def __init__(self, text, offset, max_chars=20_000):
        self.text = text
        self.cursor = SourceTextCursor(text, offset, min(len(text), offset + max_chars))
        self.depth = 0
        self.started = False

    def end_offset(self):
        cursor = self.cursor
        while cursor.has_more():
            char = cursor.current()
            if char in QUOTE_CHARACTERS:
                cursor.skip_string_literal()
            elif cursor.at_line_comment():
                cursor.skip_line_comment()
            elif char in OPENING_BRACKETS:
                self.depth += 1
                self.started = True
                cursor.advance()
            elif char in CLOSING_BRACKETS:
                self.depth -= 1
                if self.started and self.depth <= 0:
                    if char == ')' and self._function_body_follows():
                        self.depth, self.started = 0, False
                        cursor.advance()
                        continue
                    return cursor.position + 1
                cursor.advance()
            elif char == ';' and not self.started:
                return cursor.position + 1
            else:
                cursor.advance()
        return cursor.end

    def _function_body_follows(self):
        """The `)` under the cursor closes a parameter list whose function body follows."""
        index = self.cursor.position
        rest = self.text[index + 1:index + 200].lstrip()
        return rest.startswith(('{', '=>')) or bool(RETURN_TYPE_THEN_BODY.match(rest))
