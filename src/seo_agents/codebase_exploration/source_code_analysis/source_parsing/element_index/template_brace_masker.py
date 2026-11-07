"""TemplateBraceMasker: blank out balanced `{...}` expressions in Svelte / Astro / Angular markup offset-for-offset.

Uses the same MASK as template_directive_masking.py, so masked text keeps every newline and character offset.
"""

from __future__ import annotations

from seo_agents.codebase_exploration.source_code_analysis.source_parsing.element_index.template_directive_masking import MASK
from seo_agents.codebase_exploration.source_code_analysis.source_text_scanning.balanced_bracket_scanner import BalancedBracketScanner
from seo_agents.codebase_exploration.source_code_analysis.source_text_scanning.source_text_cursor import SourceTextCursor


class TemplateBraceMasker:
    """Masks balanced `{...}` expressions in Svelte / Astro / Angular markup, skipping <script> / <style> bodies.

    One pass over [start, end) with two steps: at `<script` / `<style` jump to its closing tag; at `{` mask the
    balanced expression (string-aware, BalancedBracketScanner) offset-for-offset and record its span. An unclosed
    `{` masks to where its scan stopped, and its span ends one past that point.
    """

    def __init__(self, text, start=0, end=None, skip_blocks=('script', 'style')):
        self.text = text
        self.lowercase_text = text.lower()
        self.cursor = SourceTextCursor(text, start, end)
        self.skip_blocks = skip_blocks
        self.masked_characters = list(text)
        self.spans = []

    def mask(self):
        """(masked text, [(start, end)] of every masked expression)."""
        cursor = self.cursor
        while cursor.has_more():
            if cursor.current() == '<':
                self._skip_script_or_style_block()
            if not cursor.has_more():
                break
            if cursor.current() == '{':
                self._mask_brace_expression()
                continue
            cursor.advance()
        return ''.join(self.masked_characters), self.spans

    def _skip_script_or_style_block(self):
        """At `<script` / `<style`: jump to its closing tag (or to the end when it never closes)."""
        cursor = self.cursor
        for block in self.skip_blocks:
            if self.lowercase_text.startswith('<' + block, cursor.position):
                close = self.lowercase_text.find('</' + block, cursor.position)
                cursor.jump_to(cursor.end if close < 0 else close)
                break

    def _mask_brace_expression(self):
        start = self.cursor.position
        scanner = BalancedBracketScanner(self.text, start, end=self.cursor.end)
        after_close = scanner.index_after_matching_close()
        stop = scanner.cursor.position + 1 if after_close is None else after_close
        self.spans.append((start, stop))
        for index in range(start, min(stop, len(self.masked_characters))):
            if self.masked_characters[index] != '\n':
                self.masked_characters[index] = MASK
        self.cursor.jump_to(stop)
