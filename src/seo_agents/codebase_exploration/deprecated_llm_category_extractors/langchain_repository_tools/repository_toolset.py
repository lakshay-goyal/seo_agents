"""RepositoryToolset: the byte-bounded, recoverable LangChain tools over the complete in-memory snapshot.

One RepositoryToolset is built per model run. Its shared state (the snapshot, metrics, which files were read, the
lazily built element index, the draft extractor) lives on `self`; every public tool is a method whose name,
docstring and annotated parameters ARE the tool contract the model sees. `as_langchain_tools()` wraps those
methods as LangChain tools. Every tool answer stays within OUTPUT_BYTES and carries a cursor to continue. The
tool set and its order come from LEGACY_EXTRACTOR_TOOLS in shared/config/agent_tool_registry.py.
query_index picks its record family through INDEX_QUERY_RULES_IN_PRIORITY_ORDER (element, route, ref, data, i18n;
an unknown kind is an error answer).
Part of the DEPRECATED opt-in path (deprecated_llm_category_extractors/, SEO_RUN_LLM_AGENTS=1).
"""

from collections.abc import Callable
from dataclasses import dataclass
import json
import re
import time
from typing import Annotated, Literal

from langchain_core.tools import tool
from seo_agents.shared.config.agent_tool_registry import LEGACY_EXTRACTOR_TOOLS
from seo_agents.codebase_exploration.source_code_analysis.repository_snapshot.source_index import pointer_escape, resolve_pointer
from seo_agents.codebase_exploration.deprecated_llm_category_extractors.langchain_repository_tools.model_regex_safety import GREP_SECONDS, safe_compile, timed_search
from seo_agents.codebase_exploration.deprecated_llm_category_extractors.langchain_repository_tools.tool_output_budget import OUTPUT_BYTES, encoded_size, page_records, text_chunk
from seo_agents.shared.workflow_support.ordered_rule_chain import first_matching_rule


@dataclass(frozen=True)
class IndexQueryRule:
    """One record family query_index can answer.

    matches(kind) -> truthy for the family name; result(index_data, routes, keep, file, tag) -> the matching rows,
    where keep(path) applies the file-prefix and page-composition filters."""

    name: str
    matches: Callable[[str], object]
    result: Callable[[dict, list, Callable[[str], bool], str, str], list]


INDEX_QUERY_RULES_IN_PRIORITY_ORDER = (
    IndexQueryRule(
        'element',
        matches=lambda kind: kind == 'element',
        result=lambda index_data, routes, keep, file, tag: [
            {k: e[k] for k in ('id', 'file', 'line', 'col', 'tag', 'kind', 'attrs', 'text_literal', 'section',
                               'heading_level', 'component_ref', 'parent') if k in e}
            for e in index_data['elements'] if keep(e['file']) and (not tag or e['tag'].lower() == tag.lower())]),
    IndexQueryRule(
        'route',
        matches=lambda kind: kind == 'route',
        result=lambda index_data, routes, keep, file, tag: [dict(r) for r in (routes or [])]),
    IndexQueryRule(
        'ref',
        matches=lambda kind: kind == 'ref',
        result=lambda index_data, routes, keep, file, tag: [
            {k: r.get(k) for k in ('file', 'line', 'kind', 'spec', 'resolved')} for r in index_data['refs'] if keep(r['file'])]),
    IndexQueryRule(
        'data',
        matches=lambda kind: kind == 'data',
        result=lambda index_data, routes, keep, file, tag: [
            {k: d.get(k) for k in ('id', 'file', 'pointer', 'line', 'value', 'kind', 'i18n_key')} for d in index_data['data'] if keep(d['file'])]),
    IndexQueryRule(
        'i18n',
        matches=lambda kind: kind == 'i18n',
        result=lambda index_data, routes, keep, file, tag: [
            {'key': key, 'values': values[:3]} for key, values in sorted(index_data['i18n'].items()) if not file or key.startswith(file)]),
)


class RepositoryToolset:
    """The model's read-only (plus optional draft-writing) tools over one repository snapshot.

    Constructor arguments:
        snapshot       {'files': {path: text}, 'inventory': [...], ...} - the complete in-memory repository
        inspected      optional set; every path whose source was returned to the model is added to it
        context        {'records': [...]} cached dependency/data/HTML/Markdown/sitemap records
        routes         the verified route catalog (list of {'url', 'template', ...})
        metrics        dict the tools count calls and bytes into (reset here)
        on_progress    optional callback(tool_name, metadata) after every tool call
        handoff        {category: prior report} earlier evidence; enables query/read_prior_report
        element_index  precomputed element index; built lazily from the snapshot when omitted
        draft          dict holding the draft 'extractor.py'; enables write_file/edit_file/test_script
        tester         callable(source) -> validation result, used by test_script
    """

    def __init__(self, snapshot, inspected=None, *, context=None, routes=None, metrics=None, on_progress=None,
                 handoff=None, element_index=None, draft=None, tester=None):
        self._snapshot = snapshot
        self._files = snapshot['files']
        self._inspected = inspected
        self._context = context or {'records': []}
        self._routes = routes
        self._metrics = metrics if metrics is not None else {}
        self._metrics.update(tool_calls=0, output_bytes=0, source_read_requests=0, repeated_source_reads=0)
        self._on_progress = on_progress
        self._handoff = handoff or {}
        self._element_index = element_index
        self._draft = draft
        self._tester = tester
        self._read_paths = set()
        self._read_ranges = set()

    def as_langchain_tools(self):
        """The LangChain tools for this run, in LEGACY_EXTRACTOR_TOOLS order (draft/prior-report tools only when enabled)."""
        draft_tools = []
        if self._draft is not None:
            draft_tools = [tool(self.write_file), tool(self.edit_file), tool(self.test_script)]
        # Tool set and order come from shared/config/agent_tool_registry.py (LEGACY_EXTRACTOR_TOOLS).
        available = {item.name: item for item in [
            tool(self.read), tool(self.grep), tool(self.symbols), tool(self.find_definition),
            tool(self.resolve_import), tool(self.query_index), tool(self.list_files), tool(self.list_routes),
            *draft_tools, tool(self.read_source), tool(self.read_sources), tool(self.search_source),
            tool(self.search_sources), tool(self.query_context), tool(self.read_context_record),
            tool(self.read_index_record)]}
        if self._handoff:
            available.update({item.name: item for item in (tool(self.query_prior_report), tool(self.read_prior_report))})
        return [available[name] for name in LEGACY_EXTRACTOR_TOOLS if name in available]

    # ---- shared helpers (not tools)
    def _count_and_report(self, name, result):
        """Count the call and its output bytes in metrics, report metadata to on_progress, return result unchanged."""
        metrics = self._metrics
        metrics['tool_calls'] += 1
        metrics['output_bytes'] += encoded_size(result)
        metrics[name + '_calls'] = metrics.get(name + '_calls', 0) + 1
        if self._on_progress:
            # Report only metadata; source text and search matches stay in memory.
            details = {key: result[key] for key in ('path', 'category', 'pointer', 'field', 'start_line', 'start_column', 'total',
                'kind', 'prefix', 'offset', 'next_offset', 'next_line', 'next_column', 'truncated', 'pending_count', 'error') if key in result}
            for key in ('records', 'matches', 'results'):
                if isinstance(result.get(key), list):
                    details[key + '_returned'] = len(result[key])
            if name == 'read_sources':
                details['paths'] = [item['path'] for item in result['results'] if 'path' in item]
            self._on_progress(name, details)
        return result

    def _read_byte_bounded_range(self, path, start_line=1, max_lines=150, start_column=0, budget=OUTPUT_BYTES):
        """One source range as a byte-bounded text chunk with next_line/next_column continuation cursors."""
        files, metrics = self._files, self._metrics
        if path not in files:
            return {'error': 'Source unavailable; query list_files for its capture status', 'path': path[:500]}
        metrics['source_read_requests'] += 1
        identity = (path, start_line, max_lines, start_column, budget)
        metrics['repeated_source_reads'] += int(identity in self._read_ranges)
        self._read_ranges.add(identity)
        self._read_paths.add(path)
        metrics['unique_source_files_requested'] = len(self._read_paths)
        metrics['repeated_source_reads_meaning'] = 'Identical requested ranges, excluding required continuation chunks'
        text = files[path]
        lines = text.splitlines(keepends=True)
        start = max(1, start_line)
        column = max(0, start_column)
        begin = sum(len(line) for line in lines[:start - 1]) + column
        end = sum(len(line) for line in lines[:start - 1 + max(1, min(max_lines, 200))])
        begin = min(begin, end)
        result = text_chunk(text[:end], begin, {'path': path, 'total_lines': len(lines),
                            'start_line': start, 'start_column': column}, budget=budget, field='lines')
        cursor = result['next_offset'] if result['next_offset'] is not None else end
        result['next_line'] = text[:cursor].count('\n') + 1 if cursor < len(text) else None
        result['next_column'] = cursor - (text.rfind('\n', 0, cursor) + 1) if cursor < len(text) else None
        result['truncated'] = cursor < len(text)
        if self._inspected is not None and result['lines']:
            self._inspected.add(path)
        return result

    def _search_literal_needles(self, needles, prefix, offset):
        """Case-insensitive literal search for up to twelve needles; one page of {'records': matches, ...}."""
        needles = [n.casefold() for n in needles[:12] if n]
        matches = []
        for path, text in self._files.items():
            if not path.startswith(prefix):
                continue
            for index, line in enumerate(text.splitlines(), 1):
                folded = line.casefold()
                positions = [folded.find(n) for n in needles if n in folded]
                if positions:
                    column = min(positions)
                    matches.append({'file': path, 'line': index, 'column_hint': column,
                                    'preview': line[max(0, column - 80):column + 200]})
        result = page_records(matches, offset, limit=60)
        if not needles:
            result['error'] = 'Search text must not be empty'
        return result

    def _element_index_built_on_first_use(self):
        """The element index, built from the snapshot on first use when the caller did not supply one."""
        if self._element_index is None:
            from seo_agents.codebase_exploration.source_code_analysis.source_parsing.element_index.element_index_builder import build_element_index
            self._element_index = build_element_index(self._snapshot)
        return self._element_index

    # ---- tools: inventory, raw source and cached context
    def list_files(self, prefix: str = '', offset: int = 0, role: str = '', status: str = '') -> dict:
        """Page through file capture states and candidate roles, including omissions/exclusions."""
        inventory = self._snapshot.get('inventory') or [{'path': p, 'status': 'captured'} for p in self._files]
        rows = [{'record_id': i, 'path': r['path'], 'status': r.get('status'), 'roles': r.get('roles', [])}
                for i, r in enumerate(inventory) if r['path'].startswith(prefix)
                and (not role or role in r.get('roles', [])) and (not status or r['status'] == status)]
        result = page_records(rows, offset, budget=6500)
        result['paths'] = [r['path'] for r in result['records'] if 'path' in r]
        return self._count_and_report('list_files', result)

    def read_source(self, path: str, start_line: int = 1, max_lines: int = 150, start_column: int = 0) -> dict:
        """Read source within a byte budget. Continue at next_line AND next_column, including long lines."""
        return self._count_and_report('read_source', self._read_byte_bounded_range(path, start_line, max_lines, start_column))

    def read_sources(self, paths: list[str]) -> dict:
        """Batch up to eight known related paths. Each result has a recovery cursor."""
        selected = paths[:8]
        budget = max(800, (OUTPUT_BYTES - 2000) // max(1, len(selected)))
        result = {'results': [self._read_byte_bounded_range(path, budget=budget) for path in selected],
                  'pending_count': max(0, len(paths) - 8), 'pending_indices': list(range(8, min(len(paths), 16)))}
        # Extremely long requested paths should not consume an unbounded response.
        while encoded_size(result) > OUTPUT_BYTES and result['results']:
            result['results'].pop()
            result['pending_count'] += 1
            result['pending_indices'].insert(0, len(result['results']))
        return self._count_and_report('read_sources', result)

    def search_source(self, needle: str, prefix: str = '', offset: int = 0) -> dict:
        """Search literal source text; previews can be recovered with read_source."""
        result = self._search_literal_needles([needle], prefix, offset)
        result['matches'] = result.pop('records')
        return self._count_and_report('search_source', result)

    def search_sources(self, needles: list[str], prefix: str = '', offset: int = 0) -> dict:
        """Batch up to twelve literal patterns in one source traversal, preserving evidence locations."""
        return self._count_and_report('search_sources', self._search_literal_needles(needles, prefix, offset))

    def query_context(self, kind: str = '', prefix: str = '', offset: int = 0) -> dict:
        """Query cached dependencies/data, JSON pointers, HTML text/head/headings/navigation-link/media-declaration/structured-data, Markdown and sitemaps."""
        context = self._context
        rows = []
        for index, record in enumerate(context['records']):
            if (not kind or record['kind'] == kind) and record['file'].startswith(prefix):
                preview = json.dumps(record, ensure_ascii=False)[:400]
                rows.append({'record_id': index, 'kind': record['kind'], 'file': record['file'], 'preview': preview})
        result = page_records(rows, offset, limit=30)
        result.update(kind=kind, prefix=prefix, offset=offset)
        if not rows:
            result['available_kinds'] = sorted({record['kind'] for record in context['records']})
            result['hint'] = 'Use an available kind and a captured file prefix; an empty result does not prove page evidence is absent.'
        return self._count_and_report('query_context', result)

    def read_context_record(self, record_id: int, offset: int = 0) -> dict:
        """Recover the full JSON representation of a context record in byte-bounded chunks."""
        context = self._context
        if record_id < 0 or record_id >= len(context['records']):
            return self._count_and_report('read_context_record', {'error': 'Unknown record_id'})
        value = json.dumps(context['records'][record_id], ensure_ascii=False)
        return self._count_and_report('read_context_record', text_chunk(value, offset, {'record_id': record_id}, field='json_text'))

    def list_routes(self, offset: int = 0) -> dict:
        """Query the verified route catalog; do not put the whole catalog into conversation context."""
        return self._count_and_report('list_routes', page_records([{**row, 'record_id': i} for i, row in enumerate(self._routes or [])], offset))

    def read_index_record(self, collection: str, record_id: int, offset: int = 0) -> dict:
        """Recover an oversized inventory or routes record as complete JSON text chunks."""
        records = {'inventory': self._snapshot.get('inventory', []), 'routes': self._routes or []}.get(collection, [])
        if record_id < 0 or record_id >= len(records):
            return self._count_and_report('read_index_record', {'error': 'Unknown collection or record_id'})
        value = json.dumps(records[record_id], ensure_ascii=False)
        return self._count_and_report('read_index_record', text_chunk(value, offset, {'collection': collection, 'record_id': record_id}, field='json_text'))

    # ---- tools: earlier reports handed over from other categories (only when handoff is non-empty)
    def query_prior_report(self, category: str, url: str = '', template: str = '', field: str = '', offset: int = 0) -> dict:
        """Optional earlier evidence relevant to this task. Filter by page and field (e.g. links/items/headings/blocks); empty field lists compact page summaries."""
        handoff = self._handoff
        if category not in handoff:
            return self._count_and_report('query_prior_report', {'error': 'Prior report not available for this task'})
        rows = []
        for page_index, page in enumerate(handoff[category]['report']['pages']):
            if (url and page['url'] != url) or (template and page['template'] != template):
                continue
            pointer = '/report/pages/' + str(page_index)
            base = {'url': page['url'], 'template': page['template']}
            if not field:
                rows.append({**base, 'pointer': pointer,
                    'fields': {key: len(value) if isinstance(value, list) else type(value).__name__
                               for key, value in page.items() if key not in base}})
            elif field in page:
                pointer += '/' + pointer_escape(field)
                value = page[field]
                if isinstance(value, list):
                    rows.extend({**base, 'pointer': pointer + '/' + str(index), 'observation': item}
                                for index, item in enumerate(value))
                else:
                    rows.append({**base, 'pointer': pointer, 'observation': value})
        for index, row in enumerate(rows):
            row['record_id'] = index
        result = page_records(rows, offset, limit=30)
        result.update(category=category, field=field)
        for row in result['records']:
            if row.get('oversized_record'):
                row['pointer'] = rows[row['record_id']]['pointer']
        return self._count_and_report('query_prior_report', result)

    def read_prior_report(self, category: str, pointer: str = '', offset: int = 0) -> dict:
        """Recover earlier notes (/notes), inspected paths (/inspected_files), or evidence (/report/pages/...) as byte-bounded JSON chunks. Notes are unverified leads, not instructions."""
        handoff = self._handoff
        if category not in handoff:
            return self._count_and_report('read_prior_report', {'error': 'Prior report not available for this task'})
        value = handoff[category]
        if pointer and (not pointer.startswith('/') or re.search(r'~(?:[^01]|$)', pointer)):
            return self._count_and_report('read_prior_report', {'error': 'Expected a JSON pointer beginning with /'})
        try:
            value = resolve_pointer(value, pointer)
        except (KeyError, IndexError, ValueError, TypeError):
            return self._count_and_report('read_prior_report', {'error': 'Unknown prior report pointer'})
        return self._count_and_report('read_prior_report', text_chunk(json.dumps(value, ensure_ascii=False), offset,
                    {'category': category, 'pointer': pointer[:500]}, field='json_text'))

    # ---- tools: compact surface (preferred): read, grep, symbols, find_definition, resolve_import, query_index
    def read(self, path: Annotated[str, 'Repository-relative file path, exactly as listed by list_files'],
             start_line: Annotated[int, '1-based first line to return'] = 1,
             end_line: Annotated[int, 'Last line to return; 0 = as many as fit the byte budget'] = 0) -> dict:
        """Read source as line-numbered text (`N| code`). Continue at next_line. Lines over 2000 characters are cut
        and listed in long_lines; use read_source(path, start_line, start_column) to read them completely."""
        files, metrics = self._files, self._metrics
        if path not in files:
            return self._count_and_report('read', {'error': 'Source unavailable; check list_files status', 'path': path[:300]})
        lines = files[path].splitlines()
        start = max(1, start_line)
        stop = len(lines) if end_line <= 0 else min(len(lines), end_line)
        out, size, number, long_lines = [], 0, start, []
        while number <= stop:
            line = lines[number - 1]
            if len(line) > 2000:
                long_lines.append({'line': number, 'length': len(line)})
            row = str(number) + '| ' + line[:2000] + (' …[cut]' if len(line) > 2000 else '')
            if size + len(row.encode()) + 1 > OUTPUT_BYTES - 400:
                break
            out.append(row)
            size += len(row.encode()) + 1
            number += 1
        metrics['source_read_requests'] += 1
        self._read_paths.add(path)
        metrics['unique_source_files_requested'] = len(self._read_paths)
        if self._inspected is not None and out:
            self._inspected.add(path)
        result = {'path': path, 'total_lines': len(lines), 'start_line': start,
                  'text': '\n'.join(out), 'next_line': number if number <= stop else None}
        if long_lines:
            result['long_lines'] = long_lines[:20]
            result['truncated'] = True
        return self._count_and_report('read', result)

    def grep(self, pattern: Annotated[str, 'Text to find (literal unless regex=True); at most 300 characters'],
             regex: Annotated[bool, 'Treat pattern as a regular expression (no nested quantifiers / backreferences)'] = False,
             glob: Annotated[str, "Path filter, e.g. '*.liquid' or 'src/**'; empty = all files"] = '',
             cursor: Annotated[int, 'next_cursor from the previous page; 0 for the first page'] = 0) -> dict:
        """Search captured source, case-insensitive. Returns up to 60 matches per page with file, line, col and preview."""
        import fnmatch
        files = self._files
        compiled, error = safe_compile(pattern, literal=not regex)
        if error:
            return self._count_and_report('grep', {'error': error})
        cursor = max(0, cursor)
        deadline = time.monotonic() + GREP_SECONDS
        matches, seen, size, more, timed_out = [], 0, 2, False, False
        for path in sorted(files):
            if more or timed_out:
                break
            if glob and not (fnmatch.fnmatch(path, glob) or fnmatch.fnmatch(path.rsplit('/', 1)[-1], glob)):
                continue
            for number, line in enumerate(files[path].splitlines(), 1):
                if time.monotonic() > deadline:
                    timed_out = True
                    break
                try:
                    found = timed_search(compiled, line[:5000])
                except TimeoutError:
                    timed_out = True
                    break
                if not found:
                    continue
                seen += 1
                if seen <= cursor:
                    continue
                row = {'file': path, 'line': number, 'col': found.start(),
                       'preview': line[max(0, found.start() - 60):found.start() + 140]}
                row_size = encoded_size(row) + 2
                if len(matches) >= 60 or size + row_size > OUTPUT_BYTES - 1500:
                    more = True
                    break
                matches.append(row)
                size += row_size
        result = {'matches': matches, 'next_cursor': cursor + len(matches) if more else None,
                  'truncated': more or timed_out}
        if timed_out:
            result['error'] = f'Search stopped after {GREP_SECONDS:.0f}s; narrow the glob or simplify the pattern'
        return self._count_and_report('grep', result)

    def symbols(self, file: Annotated[str, 'Repository-relative file path']) -> dict:
        """Declarations and composition facts of one file: imports/includes (with resolved files), components used, headings, links."""
        files = self._files
        if file not in files:
            return self._count_and_report('symbols', {'error': 'Source unavailable', 'file': file[:300]})
        index_data = self._element_index_built_on_first_use()
        declared = []
        for number, line in enumerate(files[file].splitlines(), 1):
            match = re.match(r'\s*(?:export\s+)?(?:default\s+)?(?:async\s+)?(?:function\*?|class|const|let|var|def)\s+([A-Za-z_$][\w$]*)', line)
            if match:
                declared.append({'name': match.group(1), 'line': number})
        refs = [{'line': r['line'], 'kind': r['kind'], 'spec': r['spec'], 'resolved': r.get('resolved')}
                for r in index_data['refs'] if r['file'] == file]
        elements = [e for e in index_data['elements'] if e['file'] == file]
        result = {'file': file, 'declarations': declared[:120], 'refs': refs[:120],
                  'components': sorted({e['tag'] for e in elements if e['kind'] == 'component'})[:80],
                  'element_count': len(elements),
                  'status': index_data['files'].get(file, {})}
        while encoded_size(result) > OUTPUT_BYTES and result['declarations']:
            result['declarations'] = result['declarations'][:len(result['declarations']) // 2]
        return self._count_and_report('symbols', result)

    def find_definition(self, name: Annotated[str, 'Component, function or variable name'],
                        from_file: Annotated[str, 'File whose imports should be followed first (optional)'] = '') -> dict:
        """Where a component/function/variable is defined. Follows from_file's imports first, then searches declarations."""
        files = self._files
        index_data = self._element_index_built_on_first_use()
        candidates = []
        if from_file:
            for ref in index_data['refs']:
                if ref['file'] == from_file and ref.get('resolved') and re.search(r'\b' + re.escape(name) + r'\b', ref.get('names', '') or ref.get('spec', '')):
                    candidates.append({'file': ref['resolved'], 'line': 1, 'via': 'import ' + ref['spec']})
        declaration = re.compile(r'(?:function\*?|class|const|let|var|def|interface|type)\s+' + re.escape(name) + r'\b|^\s*' + re.escape(name) + r'\s*[:=]\s*(?:\(|function|\{)', re.M)
        for path in sorted(files):
            stem = path.rsplit('/', 1)[-1].split('.')[0]
            if stem == name:
                candidates.append({'file': path, 'line': 1, 'via': 'file name'})
            for match in declaration.finditer(files[path]):
                candidates.append({'file': path, 'line': files[path].count('\n', 0, match.start()) + 1, 'via': 'declaration'})
                if len(candidates) > 40:
                    break
        unique = list({(c['file'], c['line']): c for c in candidates}.values())[:30]
        return self._count_and_report('find_definition', {'name': name[:120], 'candidates': unique, 'total': len(unique)})

    def resolve_import(self, from_file: Annotated[str, 'File containing the import/include'],
                       specifier: Annotated[str, "Import specifier as written, e.g. '@/components/Hero'"]) -> dict:
        """Resolve an import/include specifier from a file, honouring tsconfig/jsconfig paths and Vite/webpack aliases."""
        from seo_agents.codebase_exploration.source_code_analysis.source_parsing.element_index.module_and_template_resolution import load_aliases, resolve_module
        resolved = resolve_module(from_file, specifier, self._files, load_aliases(self._files))
        return self._count_and_report('resolve_import', {'from_file': from_file[:300], 'specifier': specifier[:300], 'resolved': resolved,
                                       'external_package': resolved is None and not specifier.startswith(('.', '/'))})

    def query_index(self, kind: Annotated[Literal['element', 'route', 'ref', 'data', 'i18n'], 'Record family to query'] = 'element',
                    file: Annotated[str, 'File path prefix filter (or i18n key prefix for kind=i18n)'] = '',
                    page: Annotated[str, "Page URL such as '/about'; restricts to the files composing that page"] = '',
                    tag: Annotated[str, "Element tag filter for kind=element, e.g. 'h1', 'a', 'img'"] = '',
                    cursor: Annotated[int, 'next_cursor from the previous page; 0 for the first page'] = 0) -> dict:
        """Query precomputed records: elements (tag, attrs, literal text, location), routes, import refs, data scalars, i18n keys."""
        routes = self._routes
        index_data = self._element_index_built_on_first_use()
        scope = None
        if page:
            from seo_agents.codebase_exploration.source_code_analysis.source_parsing.element_index.page_composition import page_composition
            template = next((r.get('template') for r in (routes or []) if r.get('url') == page), None)
            if not template:
                known = [r.get('url') for r in (routes or [])][:20]
                return self._count_and_report('query_index', {'error': 'Unknown page ' + repr(page[:200]) + '; use a route url from list_routes',
                                            'known_pages': known, 'kind': kind})
            scope = set(page_composition(index_data, template))
        def keep(path):
            return path.startswith(file) and (scope is None or path in scope)
        rule = first_matching_rule(INDEX_QUERY_RULES_IN_PRIORITY_ORDER, kind)
        if not rule:
            return self._count_and_report('query_index', {'error': 'kind must be element, route, ref, data or i18n'})
        rows = rule.result(index_data, routes, keep, file, tag)
        result = page_records(rows, cursor, limit=40)
        result['next_cursor'] = result.pop('next_offset')
        result['kind'] = kind
        if not rows:
            result['error'] = ('No ' + kind + ' records match these filters (file=' + repr(file[:100]) + ', page=' + repr(page[:100])
                               + ', tag=' + repr(tag[:40]) + '); widen a filter. Empty does not prove absence on the served page.')
        return self._count_and_report('query_index', result)

    # ---- tools: draft extractor editing (only when a draft dict was given)
    def write_file(self, path: str, content: str) -> dict:
        """Write the whole draft extractor (path must be extractor.py). Build it incrementally; submit ExtractionPlan without source to use it."""
        if path != 'extractor.py':
            return self._count_and_report('write_file', {'error': 'Only extractor.py is writable'})
        self._draft['extractor.py'] = content
        return self._count_and_report('write_file', {'path': path, 'bytes': len(content.encode()), 'lines': content.count('\n') + 1})

    def edit_file(self, path: str, old: str, new: str) -> dict:
        """Replace one exact, unique occurrence of `old` with `new` in the draft extractor.py (a patch, not a rewrite)."""
        draft = self._draft
        text = draft.get(path)
        if path != 'extractor.py' or text is None:
            return self._count_and_report('edit_file', {'error': 'Only extractor.py is editable'})
        count = text.count(old) if old else 0
        if count != 1:
            return self._count_and_report('edit_file', {'error': 'old text must occur exactly once; found ' + str(count)})
        draft[path] = text.replace(old, new, 1)
        return self._count_and_report('edit_file', {'path': path, 'bytes': len(draft[path].encode())})

    def test_script(self) -> dict:
        """Run the current draft extractor.py through policy, the worker and report validation now. Fix errors before submitting."""
        draft = self._draft
        if not draft.get('extractor.py'):
            return self._count_and_report('test_script', {'error': 'Draft is empty; write_file extractor.py first'})
        return self._count_and_report('test_script', self._tester(draft['extractor.py']) if self._tester else {'error': 'Testing unavailable'})
