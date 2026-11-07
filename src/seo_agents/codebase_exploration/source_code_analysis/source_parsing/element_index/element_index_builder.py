"""ElementIndexBuilder: one pass that turns every template-bearing file of a snapshot into the unified element index.

Whatever the stack, every element becomes a plain record with a stable ID and exact source positions:

- JSX / TSX / JS (React, Next, Remix, Gatsby, Solid, Preact, Qwik): tree-sitter;
- Vue / Svelte / Astro single-file components: markup with `{{ }}` / `{...}` masked;
- HTML and every server template language (Liquid/Shopify, PHP/WordPress, Blade,
  Twig, Jinja/Django, Nunjucks, Go/Hugo, ERB, EJS, Handlebars, Razor): template
  directives are masked offset-for-offset, then the markup is parsed, so element
  positions stay exact and directive text survives as `expr` parts;
- Markdown / MDX: headings, links, images and front matter.

Alongside elements it records:
- `data`: every user-visible-looking string in JSON / YAML / front matter, with a
  JSON pointer, so a rendered string can be traced to the data row that supplies it;
- `i18n`: translation catalogs (JSON/YAML/PO, Shopify `locales/`, Rails, Laravel,
  WordPress) flattened to `key -> value`;
- `refs`: composition edges (imports, includes, sections, partials, layouts,
  extends, get_template_part ...) resolved to captured files where possible.

`page_composition(index, template)` (page_composition.py) follows those edges to list the files that
compose one page. The LLM never has to re-implement any of this.
"""

from __future__ import annotations

from collections import defaultdict
import re
from pathlib import PurePosixPath

from seo_agents.codebase_exploration.source_code_analysis.source_parsing.element_index.content_anchored_ids import anchor_ids
from seo_agents.codebase_exploration.source_code_analysis.source_parsing.element_index.data_file_indexer import index_data_file
from seo_agents.codebase_exploration.source_code_analysis.source_parsing.element_index.data_file_string_extractors import DataFileStringExtractorFactory
from seo_agents.codebase_exploration.source_code_analysis.source_parsing.element_index.module_and_template_resolution import link_components, load_aliases, resolve_refs, shopify_sections
from seo_agents.codebase_exploration.source_code_analysis.source_parsing.element_index.element_value_source_resolver import resolve_element_value_sources
from seo_agents.codebase_exploration.source_code_analysis.source_parsing.element_index.shared_element_marking import mark_shared
from seo_agents.codebase_exploration.source_code_analysis.source_parsing.element_index.source_file_parser_factory import FileIndexingOutcome, SourceFileParserFactory, language_for


DATA_FILE_SUFFIXES = {'.json', '.yml', '.yaml', '.toml', '.po'}
TOOL_CONFIG_JSON = re.compile(r'(?:^|/)(?:tsconfig|jsconfig|composer|\.eslintrc|\.prettierrc|renovate|turbo|vercel|netlify|firebase)[\w.]*\.json$')
ELEMENT_INDEX_LIMITATIONS = (
    'Template directives are masked, not evaluated: loop and conditional context is recorded (in_loop, loop, '
    'conditional, condition), and loop/constant data sources are resolved only when they are literal arrays, '
    'same-file/imported constants or imported JSON.',
    'Expressions inside Svelte/Astro braces are opaque; elements created inside them are not indexed.',
    'YAML support covers scalar maps/lists/block scalars only (no anchors or flow collections).',
    'Composition edges are literal references; runtime-selected templates/components remain unresolved.',
)


def build_element_index(snapshot, parser_factory=None, data_extractor_factory=None):
    """Index every captured file. Pure function of the snapshot; deterministic output order.

    parser_factory (default SourceFileParserFactory()) gives the parser per language key; data_extractor_factory
    (default DataFileStringExtractorFactory()) gives the string extractor per data-file suffix. Both are created
    once per build; each create() call returns a fresh parser / extractor.

    Steps, in order: parse every file (_parse_files), index files by base name (_files_by_base_name), run the
    cross-file resolution passes (_run_resolution_passes), assemble the index (_assemble_element_index)."""
    files = snapshot['files']
    elements, data, refs = [], [], []
    i18n = {}
    consts_by_file = {}
    aliases = load_aliases(files)
    parser_factory = parser_factory or SourceFileParserFactory()
    data_extractor_factory = data_extractor_factory or DataFileStringExtractorFactory()
    file_status = _parse_files(files, parser_factory, data_extractor_factory, elements, data, refs, i18n, consts_by_file)
    by_name = _files_by_base_name(files)
    i18n_present, shells = _run_resolution_passes(elements, data, refs, i18n, files, aliases, by_name, consts_by_file)
    return _assemble_element_index(elements, data, i18n, refs, file_status, aliases, shells, i18n_present)


def _is_indexed_data_file(file, suffix):
    """JSON / YAML / TOML / PO files, except package manifests and tool configs (tsconfig, .eslintrc, vercel, ...)."""
    return suffix in DATA_FILE_SUFFIXES and 'package' not in PurePosixPath(file).name and not TOOL_CONFIG_JSON.search(file)


def _parse_files(files, parser_factory, data_extractor_factory, elements, data, refs, i18n, consts_by_file):
    """Step 1: parse every file in sorted order, appending to elements / data / refs / i18n / consts_by_file.
    Returns file -> status entry (language, status, element count, syntax_errors / truncated flags)."""
    file_status = {}
    for file in sorted(files):
        file_status[file] = _parse_one_file(file, files[file], parser_factory, data_extractor_factory,
                                            elements, data, refs, i18n, consts_by_file)
    return file_status


def _parse_one_file(file, source, parser_factory, data_extractor_factory, elements, data, refs, i18n, consts_by_file):
    """Parse one file with its language parser (and the data-file indexer), anchor its new element IDs, return its status."""
    language = language_for(file)
    suffix = PurePosixPath(file).suffix.lower()
    before = len(elements)
    outcome = FileIndexingOutcome()
    try:
        parser = parser_factory.create(language)
        if parser is not None:
            parser.parse(file, source, language, outcome, elements=elements, data=data, refs=refs, consts_by_file=consts_by_file)
        if _is_indexed_data_file(file, suffix):
            outcome.status = index_data_file(file, source, data, i18n, data_extractor_factory)
    except RecursionError:
        outcome.status, outcome.syntax_errors = 'partial', True
    anchor_ids(elements[before:])
    entry = {'language': language or suffix.lstrip('.') or 'other', 'status': outcome.status, 'elements': len(elements) - before}
    if outcome.syntax_errors:
        entry['syntax_errors'] = True
    if outcome.truncated:
        entry['truncated'] = True
    return entry


def _files_by_base_name(files):
    """Step 2: base file name -> every captured path with that name (in snapshot order)."""
    by_name = defaultdict(list)
    for path in files:
        by_name[PurePosixPath(path).name].append(path)
    return by_name


def _run_resolution_passes(elements, data, refs, i18n, files, aliases, by_name, consts_by_file):
    """Step 3: resolve refs, link components, Shopify sections, element value sources, then mark shared elements.
    Returns (i18n_present, shells)."""
    resolve_refs(refs, files, aliases, by_name)
    link_components(elements, refs, files, by_name)
    shopify_sections(files, refs)
    i18n_present = resolve_element_value_sources(elements, data, refs, files, consts_by_file, i18n)
    shells = mark_shared(elements, refs, files)
    return i18n_present, shells


def _assemble_element_index(elements, data, i18n, refs, file_status, aliases, shells, i18n_present):
    """Step 4: the element index dict (schema element-index/1.0)."""
    return {
        'schema': 'element-index/1.0',
        'elements': elements,
        'data': data,
        'i18n': i18n,
        'refs': refs,
        'files': file_status,
        'aliases': [{'prefix': p, 'target': t, 'source': s} for p, t, s in aliases if s != 'framework-default'],
        'shells': sorted(shells),
        'i18n_present': i18n_present,
        'limitations': list(ELEMENT_INDEX_LIMITATIONS),
    }


class ElementIndexBuilder:
    """Tool: unified element index (tags, text, attributes, data/i18n values, composition) with exact spans."""

    name = 'element_index'

    def __init__(self, parser_factory=None, data_extractor_factory=None):
        """parser_factory: language key -> file parser (default SourceFileParserFactory());
        data_extractor_factory: data-file suffix -> string extractor (default DataFileStringExtractorFactory())."""
        self.parser_factory = parser_factory or SourceFileParserFactory()
        self.data_extractor_factory = data_extractor_factory or DataFileStringExtractorFactory()

    def build(self, snapshot):
        """The element index of `snapshot` (see build_element_index)."""
        return build_element_index(snapshot, self.parser_factory, self.data_extractor_factory)
