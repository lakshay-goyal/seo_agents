"""Comment spans of a source file in its own language's comment syntax, so signals can skip matches inside comments.

COMMENT_SYNTAX_RULES_IN_PRIORITY_ORDER picks each language family's real comment syntax (the first rule whose
language set contains the file's language wins; no rule = no comments): `//` + `/* */` for C-like code, `/* */` for
CSS, `#` for Python / Ruby / YAML / config, and `<!-- -->` + template comments + embedded <script> / <style> code
for markup. Strings are skipped, so `'src/**/*.js'` and Svelte `{#if}` never open a comment.

    comment_ranges(text, language)       sorted (start, end) comment spans (cached per text + language)
    in_comment(text, offset, language)   True when the offset sits inside one of them
"""

from bisect import bisect_right
from collections.abc import Callable
from dataclasses import dataclass
from functools import lru_cache
import re

from seo_agents.shared.workflow_support.ordered_rule_chain import first_matching_rule


HASH_COMMENT_LANGUAGES = {'python', 'ruby', 'yaml', 'toml', 'server-config', 'text', 'other', 'dockerfile', 'makefile',
                          'procfile', 'gemfile'}
SLASH_COMMENT_LANGUAGES = {'javascript', 'typescript', 'java', 'kotlin', 'csharp', 'go', 'rust', 'dart', 'scss', 'less'}
CSS_LANGUAGES = {'css', 'sass'}
MARKUP_LANGUAGE_NAMES = {'html', 'vue', 'svelte', 'astro', 'mdx', 'markdown', 'erb', 'php', 'blade', 'twig', 'liquid',
                         'nunjucks', 'handlebars', 'ejs', 'pug', 'razor', 'jinja', 'xml'}
# Template-language comment delimiters. Svelte `{#if}` / Handlebars `{{#each}}` are blocks, not comments.
TEMPLATE_COMMENTS = {
    'twig': (('{#', '#}'),), 'nunjucks': (('{#', '#}'),), 'jinja': (('{#', '#}'),),
    'liquid': (('{% comment %}', '{% endcomment %}'), ('{%- comment -%}', '{%- endcomment -%}'), ('{% comment -%}', '{%- endcomment %}')),
    'handlebars': (('{{!--', '--}}'), ('{{!', '}}')), 'blade': (('{{--', '--}}'),), 'erb': (('<%#', '%>'),),
    'ejs': (('<%#', '%>'),), 'razor': (('@*', '*@'),),
}
SCRIPT_BLOCK = re.compile(r'<script\b[^>]*>(.*?)</script\s*>|<\?php\b(.*?)(?:\?>|\Z)', re.S | re.I)
STYLE_BLOCK = re.compile(r'<style\b[^>]*>(.*?)</style\s*>', re.S | re.I)
ASTRO_FRONTMATTER = re.compile(r'\A---\s*\n(.*?)\n---', re.S)


def _code_comments(text, start, end, *, slash=True, hash_=False, block=True):
    """Comment ranges in [start, end) of C-like or hash-comment code. Strings are skipped; '/" strings
    end at a newline (so prose apostrophes in JSX text cannot swallow following lines)."""
    ranges, i = [], start
    while i < end:
        char = text[i]
        if char in '"\'`':
            quote, i = char, i + 1
            while i < end and text[i] != quote:
                if text[i] == '\\':
                    i += 1
                elif text[i] == '\n' and quote != '`':
                    break
                i += 1
            i += 1
        elif block and text.startswith('/*', i):
            close = text.find('*/', i + 2, end)
            stop = end if close < 0 else close + 2
            ranges.append((i, stop))
            i = stop
        elif (slash and text.startswith('//', i) and not (i > 0 and text[i - 1] == ':')) or (hash_ and char == '#'):
            close = text.find('\n', i, end)
            stop = end if close < 0 else close
            ranges.append((i, stop))
            i = stop
        else:
            i += 1
    return ranges


def _delimited(text, pairs, start=0, end=None):
    end = len(text) if end is None else end
    ranges = []
    for opener, closer in pairs:
        position = text.find(opener, start, end)
        while position >= 0:
            close = text.find(closer, position + len(opener), end)
            stop = end if close < 0 else close + len(closer)
            ranges.append((position, stop))
            position = text.find(opener, stop, end)
    return ranges


def _hash_line_comments(text, language):
    """`#` comments: whole-line ones, plus trailing ones for languages where `#` after whitespace starts a comment."""
    ranges = [(m.start(1), m.end(1)) for m in re.finditer(r'(?m)^[ \t]*(#.*)$', text)]
    ranges += [(m.start(1), m.end(1)) for m in re.finditer(r'(?m)(?<=\s)(#.*)$', text)
               if language in {'ruby', 'yaml', 'toml', 'server-config', 'text'}]
    return ranges


def _markup_comments(text, language):
    """`<!-- -->`, the template engine's own comments, and code comments inside <script>, <?php ?>, <style> and
    Astro / MDX front matter."""
    ranges = _delimited(text, (('<!--', '-->'),)) + _delimited(text, TEMPLATE_COMMENTS.get(language, ()))
    for match in SCRIPT_BLOCK.finditer(text):
        group = 1 if match.group(1) is not None else 2
        ranges += _code_comments(text, match.start(group), match.end(group), hash_=group == 2)
    for match in STYLE_BLOCK.finditer(text):
        ranges += _code_comments(text, match.start(1), match.end(1), slash=False)
    if language in {'astro', 'mdx'}:
        front = ASTRO_FRONTMATTER.match(text)
        if front:
            ranges += _code_comments(text, front.start(1), front.end(1))
    return ranges


@dataclass(frozen=True)
class CommentSyntaxRule:
    """One language family's comment syntax.

    matches(language) -> truthy when the language belongs to the family; result(text, language) -> (start, end)
    comment spans (unsorted)."""

    name: str
    matches: Callable[[str], object]
    result: Callable[[str, str], list]


COMMENT_SYNTAX_RULES_IN_PRIORITY_ORDER = (
    CommentSyntaxRule('`//` and `/* */` (JS, TS, JVM, C#, Go, Rust, Dart, SCSS, Less)',
                      matches=lambda language: language in SLASH_COMMENT_LANGUAGES,
                      result=lambda text, language: _code_comments(text, 0, len(text))),
    CommentSyntaxRule('`/* */` only (CSS, Sass)',
                      matches=lambda language: language in CSS_LANGUAGES,
                      result=lambda text, language: _code_comments(text, 0, len(text), slash=False)),
    CommentSyntaxRule('python `#` (strings skipped)',
                      matches=lambda language: language == 'python',
                      result=lambda text, language: _code_comments(text, 0, len(text), slash=False, hash_=True, block=False)),
    CommentSyntaxRule('`#` line comments (Ruby, YAML, TOML, server config, shell, ...)',
                      matches=lambda language: language in HASH_COMMENT_LANGUAGES,
                      result=_hash_line_comments),
    CommentSyntaxRule('markup (`<!-- -->`, template comments, embedded script / style)',
                      matches=lambda language: language in MARKUP_LANGUAGE_NAMES,
                      result=_markup_comments),
)


@lru_cache(maxsize=256)
def comment_ranges(text, language=None):
    """Sorted (start, end) comment spans using the real comment syntax of `language`."""
    rule = first_matching_rule(COMMENT_SYNTAX_RULES_IN_PRIORITY_ORDER, language)
    ranges = rule.result(text, language) if rule else []
    return tuple(sorted(ranges))


def in_comment(text, offset, language=None):
    """True when `offset` sits inside a comment of the file's own language (`//`, `/* */`, `<!-- -->`,
    `{# #}` only for Jinja-family, `{% comment %}` for Liquid, `#` only for hash-comment languages).
    Strings are skipped, so `'src/**/*.js'` and Svelte `{#if}` do not open a comment."""
    ranges = comment_ranges(text, language)
    position = bisect_right(ranges, (offset, float('inf'))) - 1
    return position >= 0 and ranges[position][0] <= offset < ranges[position][1]
