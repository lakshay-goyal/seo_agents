"""JsxLiteralMarkupBuilder: the markup-only copy of a JSX source that the static inventory feeds to an HTML parser.

Line numbers are preserved. Every `{...}` expression is resolved in place when it is a literal, dropped when it is
`{children}`, and otherwise masked and reported as a coverage gap (it is never evaluated).
"""

from __future__ import annotations

import re

from seo_agents.codebase_exploration.source_code_analysis.source_text_scanning.balanced_bracket_scanner import BalancedBracketScanner
from seo_agents.codebase_exploration.source_code_analysis.source_text_scanning.source_text_cursor import SourceTextCursor

LITERAL_EXPRESSION = re.compile(r'''(?:"[^"\n]*"|'[^'\n]*'|\d+|true|false)''')


class JsxLiteralMarkupBuilder:
    """Markup-only JSX: (markup, gaps) where gaps are the runtime expressions left unresolved.

    Steps: cut the text to the first tag .. last `>` (blank lines keep the line numbers), copy markup characters, and
    replace each balanced `{...}` (string-aware, nested braces included) by its literal value, '' for `{children}`, or
    a mask: `"__SEO_UNRESOLVED__"` inside a tag, nothing in text, plus the expression's newlines.
    """

    def __init__(self, jsx_text):
        self.jsx_text = jsx_text
        self.markup_parts = []
        self.gaps = []

    def build(self):
        start = re.search(r'<(?:[A-Za-z]|>)', self.jsx_text)
        if not start:
            return '', []
        text = self._markup_region(start)
        cursor = SourceTextCursor(text)
        while cursor.has_more():
            if cursor.current() != '{':
                self.markup_parts.append(cursor.current())
                cursor.advance()
                continue
            self._replace_expression(text, cursor)
        markup = ''.join(self.markup_parts)
        markup = re.sub(r'<Link\b', '<a', markup).replace('</Link>', '</a>')
        return markup, self.gaps

    def _markup_region(self, first_tag):
        """From the first tag to the last `>`, with the lines before the first tag kept as blank lines."""
        text = self.jsx_text
        text = '\n' * text[:first_tag.start()].count('\n') + text[first_tag.start():]
        last = text.rfind('>')
        return text[:last + 1]

    def _replace_expression(self, text, cursor):
        """The balanced `{...}` under the cursor -> its literal value, '' for `{children}`, or a reported mask."""
        begin = cursor.position
        scanner = BalancedBracketScanner(text, begin)
        after_close = scanner.index_after_matching_close()
        cursor.jump_to(scanner.cursor.position if after_close is None else after_close)
        raw = text[begin:cursor.position]
        value = raw[1:-1].strip()
        in_tag = text.rfind('<', 0, begin) > text.rfind('>', 0, begin)
        if LITERAL_EXPRESSION.fullmatch(value):
            if in_tag:
                self.markup_parts.append(value if value.startswith(('"', "'")) else '"' + value + '"')
            else:
                self.markup_parts.append(value.strip('"\''))
        elif value == 'children':
            self.markup_parts.append('')
        else:
            self.gaps.append({'line': text[:begin].count('\n') + 1, 'expression': value, 'reason': 'runtime_expression_not_evaluated'})
            self.markup_parts.append(('"__SEO_UNRESOLVED__"' if in_tag else '') + '\n' * raw.count('\n'))
