"""Markup-language entry point: mask a file's template directives for its language, then run MarkupIndexer.

Also lists the <script> blocks (and Astro front matter) inside single-file components, so the JSX/TSX parser can
index their imports and constants.
"""

from __future__ import annotations

import re

from seo_agents.codebase_exploration.source_code_analysis.source_parsing.element_index.markup_indexer import MarkupIndexer
from seo_agents.codebase_exploration.source_code_analysis.source_parsing.element_index.template_brace_masker import TemplateBraceMasker
from seo_agents.codebase_exploration.source_code_analysis.source_parsing.element_index.template_directive_masking import BLADE_DIRECTIVE, TEMPLATE_DIRECTIVE_PATTERNS, RAZOR_EXPR, mask


MARKUP_LANGUAGE_BY_EXTENSION = {
    '.html': 'html', '.htm': 'html', '.vue': 'vue', '.svelte': 'svelte', '.astro': 'astro',
    '.liquid': 'liquid', '.php': 'php', '.twig': 'twig', '.jinja': 'jinja', '.jinja2': 'jinja', '.j2': 'jinja',
    '.njk': 'nunjucks', '.erb': 'erb', '.ejs': 'ejs', '.hbs': 'handlebars', '.handlebars': 'handlebars',
    '.mustache': 'handlebars', '.cshtml': 'razor', '.razor': 'razor', '.tpl': 'template', '.gohtml': 'go-template',
    '.tmpl': 'go-template', '.xhtml': 'html', '.shtml': 'html',
}


def parse_markup(file, source, language, sink):
    regexes = list(TEMPLATE_DIRECTIVE_PATTERNS)
    if file.endswith('.blade.php'):
        regexes.append(BLADE_DIRECTIVE)
    if language == 'razor':
        regexes.append(RAZOR_EXPR)
    masked, _ = mask(source, regexes)
    if language in {'svelte', 'astro'}:
        body_start = 0
        if language == 'astro':
            fm = re.match(r'\s*---\n(.*?)\n---', source, re.S)
            if fm:
                body_start = fm.end()
                masked = ''.join(c if c == '\n' else ' ' for c in masked[:body_start]) + masked[body_start:]
        masked, _ = TemplateBraceMasker(masked, body_start).mask()
    if language == 'html' and re.search(r'\bng-|\*ngIf|\[\w+\]=', source):
        masked, _ = TemplateBraceMasker(masked).mask()
    parser = MarkupIndexer(file, source, masked, language, sink)
    try:
        parser.feed(masked)
        parser.close()
    except (AssertionError, ValueError, IndexError):
        return True, parser.truncated
    return False, parser.truncated


def script_blocks(source):
    """(offset_line, language, code) of <script> blocks and Astro front matter in SFCs."""
    blocks = []
    fm = re.match(r'\s*---\n(.*?)\n---', source, re.S)
    if fm:
        blocks.append((source[:fm.start(1)].count('\n'), 'ts', fm.group(1)))
    for match in re.finditer(r'<script\b([^>]*)>(.*?)</script>', source, re.S | re.I):
        attrs = match.group(1)
        if re.search(r'type\s*=\s*["\']application/(?:ld\+)?json', attrs):
            continue
        language = 'ts' if re.search(r'lang\s*=\s*["\']ts', attrs) else 'js'
        blocks.append((source[:match.start(2)].count('\n'), language, match.group(2)))
    return blocks
