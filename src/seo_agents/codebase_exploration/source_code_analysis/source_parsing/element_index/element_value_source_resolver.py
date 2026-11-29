"""ElementValueSourceResolver: where an element's expression values come from (a same-file data-flow post-pass).

Resolves expressions to same-file / imported constants, loop data sources (JSON files, constant arrays) and
namespaced i18n keys. resolve_element_value_sources() runs it over every indexed element and returns whether the
repository uses i18n at all.
"""

from __future__ import annotations

from collections import defaultdict
import json
import re
from pathlib import PurePosixPath

from seo_agents.codebase_exploration.source_code_analysis.repository_snapshot.source_index import pointer_escape
from seo_agents.codebase_exploration.source_code_analysis.source_parsing.element_index.data_file_indexer import data_record, scalar_span, visible_string
from seo_agents.codebase_exploration.source_code_analysis.source_parsing.element_index.data_file_string_extractors import json_string_lines


REF_PATH = re.compile(r'''^\s*\{?\{?\s*([A-Za-z_$][\w$]*(?:\??\.[A-Za-z_$][\w$]*|\[\d+\]|\[["'][^"'\]]+["']\])*)\s*\}?\}?\s*$''')
I18N_LIBS = re.compile(r'"(?:i18next|react-i18next|next-i18next|next-intl|react-intl|vue-i18n|@nuxtjs/i18n|svelte-i18n|@inlang/[\w-]+|'
                       r'paraglide[\w-]*|@lingui/[\w-]+|astro-i18next|typesafe-i18n|rosetta|@formatjs/[\w-]+|i18n-js|polyglot|node-polyglot|'
                       r'next-translate|@ngx-translate/core|@angular/localize|i18n)"\s*:')
SCRIPT_LANGS = {'jsx', 'vue', 'svelte', 'astro'}


def ref_tokens(expr):
    """`{page.href}` / `{{ site.name }}` / `items[0].title` -> ['page', 'href']; None for anything else."""
    match = REF_PATH.match(expr or '')
    if not match:
        return None
    tokens = []
    for index, key, name in re.findall(r'''\[(\d+)\]|\[["']([^"'\]]+)["']\]|([A-Za-z_$][\w$]*)''', match.group(1).replace('?.', '.')):
        tokens.append(int(index) if index else key or name)
    return tokens or None


def literal_value_at_token_path(value, tokens):
    """Walk a literal JS value ({__obj__} objects, {__arr__} arrays) along member tokens (str keys, int indexes);
    None when a step does not exist."""
    for token in tokens:
        if isinstance(token, int):
            items = value.get('__arr__') if isinstance(value, dict) else None
            if not isinstance(items, list) or token >= len(items):
                return None
            value = items[token]
        elif isinstance(value, dict) and value.get('__obj__') and token in value:
            value = value[token]
        else:
            return None
    return value


def json_navigate(value, tokens):
    for token in tokens:
        if isinstance(value, list) and isinstance(token, int) and token < len(value):
            value = value[token]
        elif isinstance(value, dict) and not isinstance(token, int) and token in value:
            value = value[token]
        else:
            return None
    return value


class ElementValueSourceResolver:
    """Resolve same-file/imported constants, loop data sources and namespaced i18n for indexed elements."""

    def __init__(self, files, consts_by_file, refs, data):
        self.files, self.consts, self.data = files, consts_by_file, data
        self.imports = defaultdict(dict)
        for ref in refs:
            if ref['kind'] == 'import' and ref.get('resolved'):
                for name in re.findall(r'[A-Za-z_$][\w$]*', ref.get('names', '')):
                    if name not in {'as', 'type', 'default'}:
                        self.imports[ref['file']][name] = ref['resolved']
        self._json, self._json_lines = {}, {}
        self.data_seen = {(r['file'], r['pointer']) for r in data}

    def lookup(self, file, name):
        """('const', repr, defining file) | ('json', parsed, json file) | None."""
        local = self.consts.get(file, {})
        if name in local and not name.startswith('__'):
            return 'const', local[name], file
        target = self.imports.get(file, {}).get(name)
        if not target:
            return None
        if name in self.consts.get(target, {}):
            return 'const', self.consts[target][name], target
        if target.endswith('.json') and target in self.files:
            if target not in self._json:
                try:
                    self._json[target] = json.loads(self.files[target])
                except ValueError:
                    self._json[target] = None
            if self._json[target] is not None:
                return 'json', self._json[target], target
        return None

    def json_line(self, file, pointer):
        if file not in self._json_lines:
            try:
                self._json_lines[file] = {p: line for p, _, line in json_string_lines(self.files[file])}
            except (ValueError, IndexError):
                self._json_lines[file] = {}
        return self._json_lines[file].get(pointer)

    def const_record(self, file, pointer, node):
        if (file, pointer) not in self.data_seen and visible_string(node['__str__']):
            self.data_seen.add((file, pointer))
            self.data.append(data_record(file, pointer, node['__str__'], node['line'], 'const', col=node['col'],
                                         end_line=node['end_line'], end_col=node['end_col'], edit_kind='literal'))

    def collection(self, file, source):
        """Items of a loop source: (kind, defining file, pointer prefix, items) or None."""
        tokens = ref_tokens(source)
        if not tokens or isinstance(tokens[0], int):
            return None
        found = self.lookup(file, tokens[0])
        if found is None:
            return None
        kind, value, where = found
        if kind == 'const':
            node = literal_value_at_token_path(value, tokens[1:])
            items = node.get('__arr__') if isinstance(node, dict) else None
            prefix = '/' + '/'.join(pointer_escape(t) for t in tokens)
        else:
            items = json_navigate(value, tokens[1:])
            prefix = ''.join('/' + pointer_escape(t) for t in tokens[1:])
        if not isinstance(items, list):
            return None
        return kind, where, prefix, items

    def instance(self, kind, where, prefix, index, item, path):
        pointer = f'{prefix}/{index}' + ''.join('/' + pointer_escape(t) for t in path)
        if kind == 'const':
            node = literal_value_at_token_path(item, path)
            if not isinstance(node, dict) or '__str__' not in node:
                return None
            self.const_record(where, pointer, node)
            return {'value': node['__str__'], 'file': where, 'pointer': pointer, 'kind': 'literal',
                    **{k: node[k] for k in ('line', 'col', 'end_line', 'end_col')}}
        value = json_navigate(item, path)
        if not isinstance(value, str):
            return None
        line = self.json_line(where, pointer)
        result = {'value': value, 'file': where, 'pointer': pointer, 'kind': 'json', 'line': line}
        if line:
            result.update(scalar_span(self.files[where].splitlines(), line, value))
        return result

    def resolve_element(self, element):
        loop = element.get('loop')
        coll = self.collection(element['file'], loop['source']) if loop and loop.get('source') else None
        if coll:
            kind, where, prefix, items = coll
            element['template_n'] = len(items)
            element['data_source'] = {'kind': kind, 'file': where, 'pointer_prefix': prefix, 'name': loop['source']}
        exprs = [value for value in element['attrs'].values() if 'expr' in value] + [p for p in element.get('text', []) if 'expr' in p]
        for expr in exprs:
            tokens = ref_tokens(expr['expr'])
            if not tokens or isinstance(tokens[0], int):
                continue
            path = None
            if loop and loop.get('param') and tokens[0] == loop['param']:
                path = tokens[1:]
            elif loop and tokens[0] in (loop.get('destructure') or []):
                path = tokens
            if path is not None:
                expr['loop_ref'] = '.'.join(str(t) for t in path)
                if coll:
                    instances = [self.instance(coll[0], coll[1], coll[2], i, item, path) for i, item in enumerate(coll[3][:50])]
                    if instances and all(instances):
                        expr['instances'] = instances
                continue
            found = self.lookup(element['file'], tokens[0])
            if found is None:
                continue
            kind, value, where = found
            if kind == 'const':
                node = literal_value_at_token_path(value, tokens[1:])
                if isinstance(node, dict) and '__str__' in node:
                    pointer = '/' + '/'.join(pointer_escape(t) for t in tokens)
                    self.const_record(where, pointer, node)
                    source = expr.pop('expr')
                    for key in ('refs', 'strings', 'fragments', 'i18n_keys'):
                        expr.pop(key, None)
                    expr.update(literal=node['__str__'], via='const', value_origin='const', source_expr=source[:160],
                                const={'name': '.'.join(str(t) for t in tokens), 'file': where, 'pointer': pointer},
                                **{k: node[k] for k in ('line', 'col', 'end_line', 'end_col')})
            else:
                node = json_navigate(value, tokens[1:])
                if isinstance(node, str):
                    pointer = ''.join('/' + pointer_escape(t) for t in tokens[1:])
                    expr['data_ref'] = {'file': where, 'pointer': pointer, 'line': self.json_line(where, pointer), 'value': node}


def resolve_element_value_sources(elements, data, refs, files, consts_by_file, i18n):
    """Resolve value sources of every element in place and namespace its i18n keys; returns i18n_present
    (an i18n catalog or library exists). `t(...)`-shaped calls in script languages without one lose their keys."""
    flow = ElementValueSourceResolver(files, consts_by_file, refs, data)
    i18n_present = bool(i18n) or any(I18N_LIBS.search(text) for path, text in files.items()
                                     if PurePosixPath(path).name == 'package.json')
    for element in elements:
        if consts_by_file.get(element['file']) or element.get('loop'):
            flow.resolve_element(element)
        exprs = [value for value in element['attrs'].values() if 'i18n_keys' in value] + \
                [p for p in element.get('text', []) if 'i18n_keys' in p]
        if not exprs:
            continue
        if element['lang'] in SCRIPT_LANGS and not i18n_present:
            for expr in exprs:  # `t(...)`-shaped calls without any i18n library or catalog are not translations
                expr.pop('i18n_keys', None)
            continue
        namespaces = (consts_by_file.get(element['file']) or {}).get('__i18n_ns__') or {}
        for expr in exprs:
            keys = []
            for key in expr['i18n_keys']:
                for var, namespace in namespaces.items():
                    if namespace and re.search(r'(?<![\w.$])' + re.escape(var) + r'''\s*\(\s*["'`]''' + re.escape(key), expr.get('expr', '')):
                        keys.append(namespace + '.' + key)
                keys.append(key)
            expr['i18n_keys'] = list(dict.fromkeys(keys))[:6]
    return i18n_present
