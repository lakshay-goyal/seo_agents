"""Bracket matching for regex-based source scanning: find the matching bracket, blank out nested bodies.

String- and comment-aware, so route adapters can cut one object / call / array out of JS, PHP or Python source.
"""

from __future__ import annotations

from seo_agents.codebase_exploration.source_code_analysis.source_text_scanning.balanced_bracket_scanner import BalancedBracketScanner


def index_after_matching_bracket(text, start, pair='{}'):
    """Index just past the bracket matching text[start] (string/comment aware); len(text) if unbalanced."""
    open_bracket, close_bracket = pair
    after_close = BalancedBracketScanner(text, start, open_brackets=open_bracket, close_brackets=close_bracket,
                                         skips_comments=True).index_after_matching_close()
    return len(text) if after_close is None else after_close


def blank_nested_bracket_contents(body):
    """Bracketed body with nested {...}/[...] contents blanked, so only the outer object's own keys match."""
    out, depth, quote = [], 0, None
    for index, char in enumerate(body):
        if quote:
            out.append(char if depth <= 1 else ' ')
            if char == quote and body[index - 1] != '\\':
                quote = None
            continue
        if char in '"\'`':
            quote = char
            out.append(char if depth <= 1 else ' ')
        elif char in '{[':
            depth += 1
            out.append(char if depth == 1 else ' ')
        elif char in '}]':
            out.append(char if depth == 1 else ' ')
            depth -= 1
        else:
            out.append(char if depth <= 1 else ' ')
    return ''.join(out)
