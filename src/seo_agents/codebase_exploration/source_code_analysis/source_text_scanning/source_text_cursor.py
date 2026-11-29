"""SourceTextCursor: a read position in source text that character scanners move forward.

Every scanner in this package (and the masking / markup scanners that reuse it) walks text one step at a time:
look at the character under the cursor, then either move one character or skip a whole string literal or comment.
The cursor owns those movements so each scanner only states what it does with brackets, tags or tokens.
"""

from __future__ import annotations

# The three JavaScript / template quote characters a string literal can start with.
QUOTE_CHARACTERS = '"\'`'


class SourceTextCursor:
    """A position in `text` that moves forward until it reaches `end` (default: the end of the text).

    Ask what is under the cursor (`current`, `starts_with`, `at_line_comment`), then move it (`advance`, `jump_to`,
    `skip_string_literal`, `skip_line_comment`, `skip_block_comment`). A backslash escape that is the last character
    before `end` moves the position one past `end`; scanners report that position unchanged, as their original
    loops did.
    """

    def __init__(self, text, position=0, end=None):
        self.text = text
        self.position = position
        self.end = len(text) if end is None else end

    def has_more(self):
        return self.position < self.end

    def current(self):
        """The character under the cursor."""
        return self.text[self.position]

    def starts_with(self, token):
        return self.text.startswith(token, self.position)

    def advance(self, count=1):
        self.position += count

    def jump_to(self, position):
        self.position = position

    def skip_string_literal(self, *, backslash_escapes=True):
        """Move from the opening quote under the cursor to just past its closing quote (or to `end` when the string
        is unterminated). With backslash_escapes, a backslash and the character after it are skipped as one pair,
        so an escaped quote does not close the string."""
        quote = self.text[self.position]
        self.position += 1
        while self.position < self.end:
            char = self.text[self.position]
            if backslash_escapes and char == '\\':
                self.position += 2
                continue
            self.position += 1
            if char == quote:
                return

    def at_line_comment(self):
        """A `//` comment starts here (and it is not the `//` of a URL such as `https://`)."""
        return self.starts_with('//') and (self.position == 0 or self.text[self.position - 1] != ':')

    def skip_line_comment(self):
        """Move to the newline that ends the `//` comment (the newline itself is not skipped), or to `end`."""
        newline = self.text.find('\n', self.position)
        self.position = self.end if newline < 0 else newline

    def skip_block_comment(self):
        """Move just past the `*/` that closes the `/*` comment under the cursor, or to `end` when it never closes."""
        close = self.text.find('*/', self.position + 2)
        self.position = self.end if close < 0 else close + 2
