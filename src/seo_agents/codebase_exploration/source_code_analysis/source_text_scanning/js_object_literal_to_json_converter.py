"""JsObjectLiteralToJsonConverter: a JavaScript object / array literal (as written in source) -> its Python value.

Best effort and strict: the literal is rewritten token by token into JSON text and parsed. Any runtime expression
(an identifier value, a `${...}` template substitution) means the literal has no static value, and the answer is None.
"""

from __future__ import annotations

import json

from seo_agents.codebase_exploration.source_code_analysis.source_text_scanning.source_text_cursor import QUOTE_CHARACTERS, SourceTextCursor

JSON_KEYWORDS = {'true', 'false', 'null'}


class RuntimeExpressionInLiteral(Exception):
    """The literal holds a runtime expression, so it has no JSON value."""


class JsObjectLiteralToJsonConverter:
    """Rewrites one JS literal into JSON text, one token at a time, then parses it.

    Token steps (the first that applies to the character under the cursor):
        string literal      '...' / "..." / `...` -> a JSON string (a `${` substitution aborts)
        `//` or `/* */`     dropped
        word                an unquoted key (followed by `:`) becomes a JSON string; true / false / null stay;
                            any other word is an expression and aborts
        `,`                 kept unless it is a trailing comma before `}` or `]`
        anything else       copied as is (brackets, `:`, digits, whitespace)
    """

    def __init__(self, source):
        self.source = source
        self.cursor = SourceTextCursor(source)
        self.json_parts = []

    def convert(self):
        """Python value of the literal; None when it contains an expression or the rewritten text is not JSON."""
        try:
            while self.cursor.has_more():
                self._convert_next_token()
        except RuntimeExpressionInLiteral:
            return None
        try:
            return json.loads(''.join(self.json_parts))
        except ValueError:
            return None

    def _convert_next_token(self):
        cursor = self.cursor
        char = cursor.current()
        if char in QUOTE_CHARACTERS:
            self._copy_string_literal()
        elif cursor.starts_with('//'):
            cursor.skip_line_comment()
        elif cursor.starts_with('/*'):
            cursor.skip_block_comment()
        elif char.isalpha() or char in '_$@':
            self._copy_word()
        elif char == ',':
            self._copy_comma_unless_trailing()
        else:
            self.json_parts.append(char)
            cursor.advance()

    def _copy_string_literal(self):
        """The string under the cursor as a JSON string: escapes kept, single quotes unescaped, double quotes escaped,
        newlines written as \\n. An unterminated string runs to the end of the source."""
        source, length = self.source, len(self.source)
        quote = source[self.cursor.position]
        index, characters = self.cursor.position + 1, []
        while index < length and source[index] != quote:
            if source[index] == '\\' and index + 1 < length:
                characters.append(source[index:index + 2])
                index += 2
                continue
            if quote == '`' and source.startswith('${', index):
                raise RuntimeExpressionInLiteral
            characters.append(source[index])
            index += 1
        text = ''.join(characters)
        if quote != '"':
            text = text.replace('\\\'', "'").replace('"', '\\"')
        self.json_parts.append('"' + text.replace('\n', '\\n') + '"')
        self.cursor.jump_to(index + 1)

    def _copy_word(self):
        """An identifier-like word (letters, digits, `_ $ @ .`): a key, a JSON keyword, or an expression (abort)."""
        source, start = self.source, self.cursor.position
        index = start
        while index < len(source) and (source[index].isalnum() or source[index] in '_$@.'):
            index += 1
        word = source[start:index]
        rest = source[index:].lstrip()
        if rest.startswith(':'):
            self.json_parts.append(json.dumps(word))
        elif word in JSON_KEYWORDS:
            self.json_parts.append(word)
        else:
            raise RuntimeExpressionInLiteral
        self.cursor.jump_to(index)

    def _copy_comma_unless_trailing(self):
        rest = self.source[self.cursor.position + 1:].lstrip()
        if not rest.startswith(('}', ']')):
            self.json_parts.append(',')
        self.cursor.advance()
