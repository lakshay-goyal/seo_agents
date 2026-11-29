"""Which parser indexes a file: `language_for(file)` gives the language key, SourceFileParserFactory maps it to a parser.

    LANGUAGE_RULES_IN_PRIORITY_ORDER  file-name rules checked before the extension table (first match wins);
                                      no match -> MARKUP_LANGUAGE_BY_EXTENSION by suffix, else None
    PARSER_CLASSES_BY_LANGUAGE        language key -> parser class (the one place to add a source language)
    ScriptFileParser                  JS/TS(X) files (tree-sitter JSX)
    MarkdownFileParser                Markdown / MDX files
    MarkupFileParser                  HTML, Vue/Svelte/Astro and server template languages
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
import re
from pathlib import PurePosixPath

from seo_agents.codebase_exploration.source_code_analysis.source_parsing.element_index.jsx_tsx_parser import JSX_SUFFIXES, TS_SUFFIXES, JsxTsxParser
from seo_agents.codebase_exploration.source_code_analysis.source_parsing.element_index.markdown_parser import MARKDOWN, parse_markdown
from seo_agents.codebase_exploration.source_code_analysis.source_parsing.element_index.markup_language_parser import MARKUP_LANGUAGE_BY_EXTENSION, parse_markup, script_blocks
from seo_agents.codebase_exploration.source_code_analysis.source_parsing.element_index.template_composition_refs import template_refs
from seo_agents.shared.workflow_support.ordered_rule_chain import first_matching_rule


@dataclass(frozen=True)
class LanguageRule:
    """One file-name rule: matches(file, lower-cased PurePosixPath) -> truthy when the file is in `language`."""

    language: str
    matches: Callable[[str, PurePosixPath], object]


LANGUAGE_RULES_IN_PRIORITY_ORDER = (
    LanguageRule('php', matches=lambda file, path: file.lower().endswith('.blade.php')),
    LanguageRule('script', matches=lambda file, path: path.suffix in JSX_SUFFIXES or path.suffix in TS_SUFFIXES),
    LanguageRule('markdown', matches=lambda file, path: path.suffix in MARKDOWN),
    LanguageRule('html', matches=lambda file, path: path.suffix == '.html' and re.search(r'(?:^|/)layouts?/', file)),
    LanguageRule('erb', matches=lambda file, path: file.endswith(('.html.erb', '.erb'))),
    LanguageRule('twig', matches=lambda file, path: file.endswith('.html.twig')),
)


def language_for(file):
    """Language key of a file: the first LANGUAGE_RULES_IN_PRIORITY_ORDER match, else MARKUP_LANGUAGE_BY_EXTENSION by
    suffix (None for files with no elements)."""
    path = PurePosixPath(file.lower())
    rule = first_matching_rule(LANGUAGE_RULES_IN_PRIORITY_ORDER, file, path)
    if rule is not None:
        return rule.language
    return MARKUP_LANGUAGE_BY_EXTENSION.get(path.suffix)


@dataclass
class FileIndexingOutcome:
    """What indexing one file produced: its status and whether it had syntax errors or was truncated."""

    status: str = 'skipped'
    syntax_errors: bool = False
    truncated: bool = False


class ScriptFileParser:
    """JS/TS(X) files: JSX elements, imports and literal constants (generated / huge files are skipped)."""

    def __init__(self, script_parser=None):
        self.script_parser = script_parser or JsxTsxParser()

    def parse(self, file, source, language, outcome, *, elements, data, refs, consts_by_file):
        if 'node_modules' in file or file.endswith(('.d.ts', '.min.js')) or len(source) > 400_000:
            outcome.status = 'skipped-generated'
        else:
            consts = {}
            outcome.syntax_errors = self.script_parser.parse(file, source, elements, refs, consts=consts)
            consts_by_file[file] = consts
            outcome.status = 'indexed'


class MarkdownFileParser:
    """Markdown / MDX files: elements, front-matter data, MDX imports and template refs (front-matter layout)."""

    def parse(self, file, source, language, outcome, *, elements, data, refs, consts_by_file):
        suffix = PurePosixPath(file).suffix.lower()
        parse_markdown(file, source, elements, data)
        if suffix == '.mdx':
            for match in re.finditer(r'''^import\s+[^;\n]+?from\s+['"]([^'"]+)['"]''', source, re.M):
                refs.append({'file': file, 'line': source.count('\n', 0, match.start()) + 1, 'kind': 'import', 'spec': match.group(1)})
        template_refs(file, source, 'markdown', refs)
        outcome.status = 'indexed'


class MarkupFileParser:
    """HTML, Vue/Svelte/Astro and server template files: markup elements, template refs and SFC <script> blocks."""

    def __init__(self, script_parser=None):
        self.script_parser = script_parser or JsxTsxParser()

    def parse(self, file, source, language, outcome, *, elements, data, refs, consts_by_file):
        outcome.syntax_errors, outcome.truncated = parse_markup(file, source, language, elements)
        template_refs(file, source, language, refs)
        if language in {'vue', 'svelte', 'astro', 'html'}:
            consts = {}
            for line_offset, script_language, code in script_blocks(source):
                sink = []
                self.script_parser.parse(file, code, sink, refs, language='tsx' if script_language == 'ts' and language == 'astro' else script_language,
                                         line_offset=line_offset, consts=consts)
                elements.extend(e for e in sink if e['kind'] != 'fragment')
            consts_by_file[file] = consts
        outcome.status = 'indexed'


# Registry: language key (from `language_for`) -> parser class. The one place to add a source language (Open/Closed).
PARSER_CLASSES_BY_LANGUAGE = {
    'script': ScriptFileParser,
    'markdown': MarkdownFileParser,
    'html': MarkupFileParser, 'vue': MarkupFileParser, 'svelte': MarkupFileParser, 'astro': MarkupFileParser,
    'liquid': MarkupFileParser, 'php': MarkupFileParser, 'twig': MarkupFileParser, 'jinja': MarkupFileParser,
    'nunjucks': MarkupFileParser, 'erb': MarkupFileParser, 'ejs': MarkupFileParser, 'handlebars': MarkupFileParser,
    'razor': MarkupFileParser, 'template': MarkupFileParser, 'go-template': MarkupFileParser,
}


class SourceFileParserFactory:
    """Factory: the parser for a language key, or None for a file with no elements (data files, images, ...)."""

    def __init__(self, parser_classes_by_language=None):
        self.parser_classes_by_language = parser_classes_by_language or PARSER_CLASSES_BY_LANGUAGE

    def create(self, language):
        parser_class = self.parser_classes_by_language.get(language)
        return parser_class() if parser_class else None
