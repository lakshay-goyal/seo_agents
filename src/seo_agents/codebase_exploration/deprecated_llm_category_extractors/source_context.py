"""Deterministic repository context, built once; candidates retain their method.

build_source_context() reads each snapshot file through SOURCE_FILE_RULES_IN_PRIORITY_ORDER (JSON, JS/TS, HTML,
Markdown, sitemap XML, robots.txt: the first rule that matches the file's suffix / name parses it; other files are
only listed in the coverage). Part of the DEPRECATED opt-in path (SEO_RUN_LLM_AGENTS=1).
"""

from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass
from html.parser import HTMLParser
import json
import posixpath
from pathlib import PurePosixPath
import xml.etree.ElementTree as ET

from seo_agents.codebase_exploration.source_code_analysis.source_parsing.safe_xml_parser import XMLParseError, safe_xml_fromstring
from seo_agents.codebase_exploration.source_code_analysis.repository_snapshot.source_index import pointer_escape
from seo_agents.shared.workflow_support.ordered_rule_chain import first_matching_rule

from tree_sitter import Language, Parser
import tree_sitter_javascript
import tree_sitter_typescript


def strict_json(source):
    def reject_constant(value):
        raise ValueError('Non-JSON numeric constant: ' + value)
    return json.loads(source, parse_constant=reject_constant)


class SourceHTML(HTMLParser):
    """Literal HTML evidence; never simulates templates or a rendered DOM."""
    def __init__(self, file):
        super().__init__(convert_charrefs=True)
        self.file, self.records, self.stack = file, [], []
        self.script = None

    def ref(self, kind):
        line, column = self.getpos()
        return {'file': self.file, 'line': line, 'column': column,
                'source_id': f'{self.file}:{line}:{column}:{kind}', 'method': 'literal-html-source'}

    def finish_record(self, node, *, closed=False):
        if node.get('record') is not None:
            key = 'anchor_text' if node['tag'] == 'a' else 'text'
            node['record'][key] = ' '.join(''.join(node['parts']).split())
            node['record']['element_closed'] = closed

    def handle_starttag(self, tag, attributes):
        attrs = dict(attributes)
        node = {'tag': tag, 'attributes': attrs, 'ref': self.ref(tag), 'parts': []}
        section = next((n['tag'] for n in reversed(self.stack)
                        if n['tag'] in {'main', 'article', 'nav', 'header', 'footer', 'aside', 'section'}), 'body')
        node['section'] = section
        if tag == 'script' and (attrs.get('type') or '').lower() == 'application/ld+json':
            self.script = {**self.ref('json-ld'), 'kind': 'structured-data', 'raw': ''}
        if tag in {'meta', 'link', 'base', 'html'}:
            self.records.append({**self.ref(tag), 'kind': 'head-declaration', 'tag': tag, 'attributes': attrs})
        if tag == 'a' and 'href' in attrs:
            record = {**node['ref'], 'kind': 'navigation-link', 'raw_value': attrs['href'],
                      'attributes': attrs, 'section': section, 'anchor_text': '',
                      'image_alternatives': [], 'element_closed': False}
            self.records.append(record)
            node['record'] = record
        if tag in {'img', 'video', 'audio', 'source', 'track', 'iframe'}:
            self.records.append({**node['ref'], 'kind': 'media-declaration', 'tag': tag,
                                 'attributes': attrs, 'section': section})
        if tag == 'img' and attrs.get('alt'):
            for ancestor in self.stack:
                if ancestor['tag'] == 'a' and ancestor.get('record') is not None:
                    ancestor['record']['image_alternatives'].append(attrs['alt'])
        if tag == 'title' or tag in {'h1', 'h2', 'h3', 'h4', 'h5', 'h6'}:
            record = {**node['ref'], 'kind': 'head-declaration' if tag == 'title' else 'heading',
                      'tag': tag, 'text': '', 'element_closed': False}
            if tag != 'title':
                record.update(level=int(tag[1]), section=section)
            self.records.append(record)
            node['record'] = record
        if tag not in {'meta', 'link', 'base', 'img', 'br', 'hr', 'input', 'source', 'area', 'embed', 'wbr', 'col', 'param', 'track'}:
            self.stack.append(node)

    def handle_endtag(self, tag):
        if tag == 'script' and self.script is not None:
            try:
                self.script['value'] = strict_json(self.script['raw'])
                self.script['parse_status'] = 'valid-json'
            except (ValueError, RecursionError) as error:
                self.script.update(parse_status='invalid-json', parse_error=str(error))
            self.script['validation_scope'] = 'JSON syntax only; schema/search-feature eligibility unverified'
            self.records.append(self.script)
            self.script = None
        for index in range(len(self.stack) - 1, -1, -1):
            if self.stack[index]['tag'] == tag:
                for node in self.stack[index:]:
                    self.finish_record(node, closed=node['tag'] == tag)
                del self.stack[index:]
                break

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)
        self.handle_endtag(tag)

    def handle_data(self, data):
        if self.script is not None:
            self.script['raw'] += data
        if any(n['tag'] in {'script', 'style'} for n in self.stack):
            return
        for node in self.stack:
            if node.get('record') is not None:
                node['parts'].append(data)
        if not data.strip():
            return
        if self.stack:
            self.records.append({**self.ref('text'), 'kind': 'literal-text', 'text': data,
                                 'tag': self.stack[-1]['tag'], 'ancestors': [n['tag'] for n in self.stack],
                                 'section': next((n['tag'] for n in reversed(self.stack)
                                     if n['tag'] in {'main', 'article', 'nav', 'header', 'footer', 'aside', 'section'}), 'body'),
                                 'visibility': 'unverified'})

    def close(self):
        super().close()
        for node in self.stack:
            self.finish_record(node)
        self.stack.clear()
        if self.script is not None:
            self.script.update(parse_status='unterminated-script', validation_scope='not-validated')
            self.records.append(self.script)
            self.script = None


def json_values(value, pointer=''):
    if isinstance(value, dict):
        for key, child in value.items():
            yield from json_values(child, pointer + '/' + pointer_escape(key))
    elif isinstance(value, list):
        for index, child in enumerate(value):
            yield from json_values(child, pointer + '/' + str(index))
    else:
        yield pointer, value


def resolve_relative_import_in_snapshot(file, specifier, files):
    """Snapshot path of a relative import (tries extensions and index files), or None."""
    if not specifier.startswith('.'):
        return None
    base = posixpath.normpath(posixpath.join(posixpath.dirname(file), specifier))
    candidates = [base] + [base + ext for ext in ('.ts', '.tsx', '.js', '.jsx', '.json', '.vue', '.svelte', '.astro')]
    candidates += [base + '/index' + ext for ext in ('.ts', '.tsx', '.js', '.jsx')]
    return next((path for path in candidates if path in files), None)


def syntax_context(file, source, files, parsers):
    suffix = PurePosixPath(file).suffix
    language = 'tsx' if suffix == '.tsx' else 'ts' if suffix in {'.ts', '.mts', '.cts'} else 'js'
    if language not in parsers:
        factory = tree_sitter_typescript.language_tsx if language == 'tsx' else tree_sitter_typescript.language_typescript if language == 'ts' else tree_sitter_javascript.language
        parsers[language] = Parser(Language(factory()))
    root = parsers[language].parse(source.encode()).root_node
    records, stack = [], [root]
    while stack:
        node = stack.pop()
        stack.extend(reversed(node.named_children))
        target = None
        kind = None
        if node.type in {'import_statement', 'export_statement'}:
            target = node.child_by_field_name('source')
            kind = 'module-dependency'
        elif node.type == 'call_expression':
            function = node.child_by_field_name('function')
            name = function.text.decode() if function else ''
            if name in {'require', 'import', 'fetch', 'axios.get'}:
                args = node.child_by_field_name('arguments')
                target = args.named_children[0] if args and args.named_children else None
                kind = 'module-dependency' if name in {'require', 'import'} else 'data-source-call'
        if target is not None:
            literal = target.type == 'string'
            specifier = target.text.decode()[1:-1] if literal else None
            records.append({'kind': kind, 'file': file, 'line': node.start_point.row + 1,
                            'column': node.start_point.column, 'specifier': specifier,
                            'source_id': f'{file}:{node.start_point.row + 1}:{node.start_point.column}:{kind}',
                            'expression': target.text.decode() if not literal else None,
                            'resolved_file': resolve_relative_import_in_snapshot(file, specifier, files) if literal and kind == 'module-dependency' else None,
                            'method': 'tree-sitter', 'syntax_has_errors': root.has_error,
                            'availability': 'source-reference-only; no package, API or CMS request performed'})
    return records, root.has_error


@dataclass(frozen=True)
class SourceContextFindings:
    """The lists a source-file rule appends to (shared with build_source_context, which reads them afterwards)."""

    records: list
    packages: list
    parse_errors: list
    parsed: Counter


def _json_file_records(file, source, files, parsers, found):
    document = strict_json(source)
    found.parsed['json'] += 1
    if PurePosixPath(file).name == 'package.json' and isinstance(document, dict):
        dependencies = {**document.get('dependencies', {}), **document.get('devDependencies', {})}
        found.packages.append({'file': file, 'root': posixpath.dirname(file) or '.', 'name': document.get('name'),
                               'frameworks': sorted(set(dependencies) & {'next', 'react', 'vue', 'nuxt', 'svelte', '@sveltejs/kit', 'astro', '@angular/core', 'gatsby', '@11ty/eleventy'}),
                               'workspaces': document.get('workspaces')})
    for pointer, value in json_values(document):
        found.records.append({'kind': 'json-value', 'file': file, 'pointer': pointer,
                              'value': value, 'source_id': file + '#' + pointer,
                              'method': 'json-parser', 'page_visibility': 'unestablished'})


def _script_file_records(file, source, files, parsers, found):
    syntax_records, errors = syntax_context(file, source, files, parsers)
    found.records.extend(syntax_records)
    found.parsed['javascript-typescript'] += 1
    if errors:
        found.parse_errors.append({'file': file, 'reason': 'syntax-errors; partial AST candidates retained'})


def _html_file_records(file, source, files, parsers, found):
    parser = SourceHTML(file)
    parser.feed(source)
    parser.close()
    found.records.extend(parser.records)
    found.parsed['html'] += 1


def _markdown_file_records(file, source, files, parsers, found):
    found.records.append({'kind': 'content-document', 'file': file, 'line': 1,
                          'corpus_ref': '/source_corpus/' + pointer_escape(file),
                          'method': 'raw-markdown-reference', 'page_visibility': 'unestablished'})


def _sitemap_file_records(file, source, files, parsers, found):
    root = safe_xml_fromstring(source)
    for element in root.iter():
        if element.tag.rsplit('}', 1)[-1] == 'loc' and element.text:
            found.records.append({'kind': 'sitemap-child' if root.tag.rsplit('}', 1)[-1] == 'sitemapindex' else 'sitemap-url',
                                  'file': file, 'value': element.text.strip(), 'method': 'xml-parser'})
    found.parsed['sitemap'] += 1


def _robots_file_records(file, source, files, parsers, found):
    found.records.append({'kind': 'robots-declaration', 'file': file, 'line': 1,
                          'raw': source, 'method': 'raw-source', 'deployed_behavior': 'unverified'})


@dataclass(frozen=True)
class SourceFileRule:
    """One kind of snapshot file and how it becomes source records.

    matches(file, suffix) -> truthy for this kind; apply(file, source, files, parsers, found) appends to `found`."""

    name: str
    matches: Callable[[str, str], object]
    apply: Callable[[str, str, dict, dict, SourceContextFindings], None]


SOURCE_FILE_RULES_IN_PRIORITY_ORDER = (
    SourceFileRule('JSON', matches=lambda file, suffix: suffix == '.json', apply=_json_file_records),
    SourceFileRule('JavaScript / TypeScript',
                   matches=lambda file, suffix: suffix in {'.js', '.jsx', '.mjs', '.cjs', '.ts', '.tsx', '.mts', '.cts'},
                   apply=_script_file_records),
    SourceFileRule('HTML', matches=lambda file, suffix: suffix in {'.html', '.htm'}, apply=_html_file_records),
    SourceFileRule('Markdown / MDX', matches=lambda file, suffix: suffix in {'.md', '.mdx'}, apply=_markdown_file_records),
    SourceFileRule('sitemap XML', matches=lambda file, suffix: 'sitemap' in PurePosixPath(file).name and suffix == '.xml',
                   apply=_sitemap_file_records),
    SourceFileRule('robots.txt', matches=lambda file, suffix: PurePosixPath(file).name == 'robots.txt',
                   apply=_robots_file_records),
)


def build_source_context(snapshot):
    """Parse every snapshot file into source records, packages, parse errors and coverage (DEPRECATED extractor)."""
    files = snapshot['files']
    records, packages, parse_errors, parsers, coverage = [], [], [], {}, []
    parsed = Counter()
    found_so_far = SourceContextFindings(records, packages, parse_errors, parsed)
    for file, source in files.items():
        suffix = PurePosixPath(file).suffix.lower()
        before = len(records)
        try:
            rule = first_matching_rule(SOURCE_FILE_RULES_IN_PRIORITY_ORDER, file, suffix)
            if rule:
                rule.apply(file, source, files, parsers, found_so_far)
        except (ValueError, RecursionError, ET.ParseError, XMLParseError, TypeError, AttributeError) as error:
            parse_errors.append({'file': file, 'reason': type(error).__name__, 'detail': str(error)[:300]})
        coverage.append({'file': file, 'records': len(records) - before,
                         'status': 'partial-or-invalid' if parse_errors and parse_errors[-1]['file'] == file else
                         'indexed' if suffix in {'.json', '.js', '.jsx', '.mjs', '.cjs', '.ts', '.tsx', '.mts', '.cts', '.html', '.htm', '.md', '.mdx'}
                         or len(records) > before else 'source-available-unparsed'})
    return {'records': records, 'packages': packages, 'parse_errors': parse_errors,
            'file_coverage': coverage,
            'parse_counts': dict(parsed), 'limitations': [
                'Dependencies are literal module edges, not a complete execution/data-flow graph.',
                'JSON values and Markdown are source candidates; page usage requires composition evidence.',
                'Vue/Svelte/Astro and server template semantics are explored by agents, not this JS/HTML index.',
                'Sitemap/robots files describe source intentions; no remote child sitemap is fetched.']}


class SourceContextBuilder:
    """Tool: tree-sitter import / JSON / HTML records used by the legacy LLM extractor agents."""

    name = 'source_context'

    def build(self, snapshot):
        return build_source_context(snapshot)
