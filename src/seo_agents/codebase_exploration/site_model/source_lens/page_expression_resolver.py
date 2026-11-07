"""Resolve an element's text or attribute to a value + edit location (literal, block, prop, i18n, front matter, CMS, computed).

Also parses the page's own front matter, which the resolver and the head step read page variables from.
"""

from __future__ import annotations

import posixpath
import re

from seo_agents.codebase_exploration.source_code_analysis.source_parsing.element_index.element_record_fields import norm_text
from seo_agents.codebase_exploration.site_model.source_lens.template_blocks import BLOCK_USE, template_blocks
from seo_agents.codebase_exploration.site_model.source_lens.value_field_records import SPAN_KEYS, edit_of, value_field_record, instance_edit

CMS_EXPR = re.compile(r'\b(?:page_title|page_description|shop\.name|product\.|collection\.|article\.|blog\.|settings\.|section\.settings|'
                      r'block\.settings|the_title|the_content|the_excerpt|wp_title|get_the_title|bloginfo|the_post_thumbnail|'
                      r'get_the_post_thumbnail|the_permalink|get_permalink|single_post_title|the_author|get_field|the_field|'
                      r'@post\.|\$post->|\{\{\s*@?(?:post|page|site|blog)\.\w|\.Content\b|content_for_layout|wp_head)', re.I)
STATIC_URL = [
    (re.compile(r'''\b(?:home_url|site_url|get_home_url|get_site_url|url|asset|secure_url|secure_asset|static|url_for)\s*\(\s*['"]([^'"]*)['"]'''), None),
    (re.compile(r'''\{%-?\s*static\s+['"]([^'"]+)['"]'''), '/static/'),
    (re.compile(r'''['"]([^'"]+)['"]\s*\|\s*(?:relative_url|absolute_url|relURL|absURL|relLangURL|absLangURL|url)\b'''), ''),
    (re.compile(r'''\broutes\.root_url\b'''), '/'),
]
TERNARY = re.compile(r'''^\s*\{?\s*[^?{}]+\?\s*(["'`])([^"'`]*)\1\s*:\s*(["'`])([^"'`]*)\3\s*\}?\s*$''')
NAMED_ROUTE = re.compile(r'''\{%-?\s*url\s+['"]([\w:\-]+)['"]|\broute\s*\(\s*['"]([\w.\-]+)['"]|\burl_for\s*\(\s*['"]([\w.\-]+)['"]''')


class PageExpressionResolver:
    def __init__(self, ctx, page, composition, page_files, front):
        self.ctx, self.page, self.composition = ctx, page, composition
        self.page_files = page_files    # template subtree (rank 2); others are layouts/shared
        self.front = front              # page front matter {key: (value, line)}
        self.blocks = template_blocks(ctx.files, composition)
        self.limitations = []

    def rank(self, element):
        return 2 if element['file'] in self.page_files else 1

    def prop_usages(self, element):
        """Usages of the component file that defines `element`, restricted to this page."""
        usages = [u for u in self.ctx.usages.get(element['file'], []) if u['file'] in self.composition]
        defined_in = element.get('component_fn')
        if defined_in and any(u.get('component_fn_ref') for u in usages):
            # several components in one file: only call sites of the component that renders `element`
            usages = [u for u in usages if u.get('component_fn_ref') == defined_in or
                      (not u.get('component_fn_ref') and u['file'] != element['file'])]
        return usages

    def resolve_expr(self, expr, element, attr=None):
        """Resolve one expression part to a field (value, method, edit).

        Tries the resolvers of EXPRESSION_RESOLVERS_IN_PRIORITY_ORDER in order; the first one that returns a
        field wins (a resolver returns None to pass). No resolver: a `computed` field at the element."""
        source = expr.get('expr', '')
        for resolver in self.EXPRESSION_RESOLVERS_IN_PRIORITY_ORDER:
            field = resolver(self, expr, source, element, attr)
            if field is not None:
                return field
        return value_field_record(None, 'source-expression', edit_of(element, 'computed', via=source[:160]), 0.3)

    def _resolve_loop_instances(self, expr, source, element, attr):
        """Looped template (`items.map(item => ...)`, v-for, {#each}): one value per data row."""
        instances = expr.get('instances') or []
        if instances:
            return value_field_record(None, 'source-expression', edit_of(element, 'computed', attr=attr, via=source[:120]), 0.3,
                                      candidates=[{'value': i['value'], **instance_edit(i, element)} for i in instances], loop_ref=expr.get('loop_ref'))
        return None

    def _resolve_data_reference(self, expr, source, element, attr):
        """A value read from a data file (JSON / YAML pointer)."""
        if expr.get('data_ref'):
            ref = expr['data_ref']
            return value_field_record(ref['value'], 'source-literal', {'kind': 'json', 'file': ref['file'], 'line': ref.get('line'),
                                      'pointer': ref['pointer'], 'via': source[:120]}, 0.9)
        return None

    def _resolve_i18n_catalog_key(self, expr, source, element, attr):
        """Catalog lookups first (namespaced keys come before bare ones)."""
        for key in expr.get('i18n_keys') or []:
            entry = self.ctx.i18n(key)
            if entry:
                return value_field_record(entry['value'], 'source-i18n', {'kind': 'i18n', 'file': entry['file'], 'line': entry['line'],
                                          'i18n_key': key, 'pointer': entry.get('pointer'), 'via': source[:120]}, 0.9)
        return None

    def _resolve_gettext_msgid(self, expr, source, element, attr):
        """gettext style: the literal msgid is the visible default-language copy."""
        for key in expr.get('i18n_keys') or []:
            if ' ' in key or not re.fullmatch(r'[\w.\-:]+', key):
                return value_field_record(key, 'source-literal', edit_of(element, 'i18n', i18n_key=key, via='gettext msgid'), 0.85)
        return None

    def _resolve_ternary(self, expr, source, element, attr):
        """Both branches are candidates; the rendered lens (or a human) picks the live one."""
        branches = TERNARY.match(source)
        if branches:
            edit = edit_of(element, 'literal', attr=attr) if attr else edit_of(element, 'computed')
            return value_field_record(None, 'source-expression', edit | {'via': source[:120]}, 0.4, conditional=True,
                                      candidates=[{'value': branches.group(2), 'branch': 'then', **edit}, {'value': branches.group(4), 'branch': 'else', **edit}])
        return None

    def _resolve_template_block(self, expr, source, element, attr):
        """A template block / section / @yield in the page's layout chain (or the @yield default)."""
        block = BLOCK_USE.search(source)
        if block:
            name = block.group(1) or block.group(2) or block.group(4)
            if name in self.blocks:
                literal, file, line = self.blocks[name]
                if literal is not None:
                    return value_field_record(literal, 'source-literal', {'kind': 'literal', 'file': file, 'line': line, 'via': 'template block ' + name}, 0.9)
                return value_field_record(None, 'source-expression', {'kind': 'computed', 'file': file, 'line': line, 'via': 'template block ' + name}, 0.4)
            if block.group(3) is not None:
                return value_field_record(block.group(3), 'source-literal', edit_of(element, 'literal', via='@yield default'), 0.8)
        return None

    def _resolve_component_prop(self, expr, source, element, attr):
        """A component prop: the literal passed at the call site(s) of the component on this page."""
        name = prop_name(source)
        if not name:
            return None
        usages = self.prop_usages(element)
        values = []
        for usage in usages:
            attr_value = usage['attrs'].get(name)
            if attr_value and 'literal' in attr_value:
                values.append((attr_value['literal'], usage))
            elif name == 'children' and usage.get('text_literal'):
                values.append((usage['text_literal'], usage))

        def call_site(usage):
            extra = {'attr': name} if name in usage['attrs'] else {}
            return edit_of(usage, 'prop', prop=name, via=f'<{usage["tag"]} {name}=...> -> {element["file"]}',
                           prop_flow={'component': usage['tag'], 'prop': name, 'defined_in': element['file'],
                                      'call_site': {'file': usage['file'], 'line': usage['line'], 'col': usage.get('col', 0)}}, **extra)
        if len({v for v, _ in values}) == 1:
            value, usage = values[0]
            edit = call_site(usage)
            if len(values) > 1:
                edit['also_at'] = [{'file': u['file'], 'line': u['line']} for _, u in values[1:10]]
            return value_field_record(value, 'source-literal', edit, 0.9)
        if len(values) > 1:
            return value_field_record(None, 'source-expression', edit_of(element, 'prop', prop=name), 0.3,
                                      candidates=[{'value': v, **call_site(u)} for v, u in values[:10]])
        return None

    def _resolve_front_matter_variable(self, expr, source, element, attr):
        """{{ page.title }} / {{ site.description }} / {{ .Title }} from the page front matter or the site config."""
        fm = front_matter_var(source)
        if fm:
            scope, key = fm
            if scope == 'page' and key in self.front:
                value, line = self.front[key]
                return value_field_record(value, 'front-matter', {'kind': 'markdown', 'file': self.page['template'], 'line': line, 'pointer': '/' + key}, 0.9)
            if scope == 'site' and key in self.ctx.site_config:
                entry = self.ctx.site_config[key]
                return value_field_record(entry['value'], 'front-matter', {'kind': 'yaml' if entry['file'].endswith(('.yml', '.yaml')) else 'toml',
                                          'file': entry['file'], 'line': entry['line'], 'pointer': '/' + key}, 0.85)
        return None

    def _resolve_cms_expression(self, expr, source, element, attr):
        """A CMS template expression (WordPress, Shopify, Ghost, Hugo .Content, ...): edited in the CMS."""
        if CMS_EXPR.search(source):
            return value_field_record(None, 'source-expression', edit_of(element, 'cms', via=source[:120]), 0.5)
        return None

    def _resolve_static_url(self, expr, source, element, attr):
        """url()/asset()/static/relative_url helpers and named routes in a URL-valued attribute."""
        url = static_url(source, self.ctx)
        if url is not None and attr in {'href', 'src', 'to', 'action', 'content'}:
            return value_field_record(url, 'source-literal', edit_of(element, 'literal', via=source[:120]), 0.85)
        return None

    def _resolve_imported_asset(self, expr, source, element, attr):
        """`{heroImage}` / `{logo.src}` bound to an imported image file."""
        imported = imported_asset(source, element, self.ctx)
        if imported:
            return value_field_record(imported, 'source-literal', {'kind': 'literal', 'file': imported, 'line': 1, 'via': 'imported asset'}, 0.8)
        return None

    # Chain of Responsibility: the resolvers resolve_expr tries, first match wins (the order of the former if-chain).
    EXPRESSION_RESOLVERS_IN_PRIORITY_ORDER = (
        _resolve_loop_instances,
        _resolve_data_reference,
        _resolve_i18n_catalog_key,
        _resolve_gettext_msgid,
        _resolve_ternary,
        _resolve_template_block,
        _resolve_component_prop,
        _resolve_front_matter_variable,
        _resolve_cms_expression,
        _resolve_static_url,
        _resolve_imported_asset,
    )

    def text_field(self, element, _depth=0):
        parts = element.get('text', [])
        if element.get('text_literal') and not any('expr' in part or part.get('via') == 'const' for part in parts):
            return value_field_record(element['text_literal'], 'source-literal', edit_of(element), 0.95 if element.get('contiguous', True) else 0.85)
        if not parts and not element.get('text_literal') and _depth < 6:
            # `<a><span>{item.label}</span></a>`: the visible text lives in exactly one descendant.
            bearing = [c for c in self.ctx.children.get(element['id'], []) if c.get('text') or c.get('text_literal')
                       or self.ctx.children.get(c['id'])]
            if len(bearing) == 1:
                return self.text_field(bearing[0], _depth + 1)
        exprs = [p for p in parts if 'expr' in p]
        if len(exprs) == 1 and exprs[0].get('instances') and not any('literal' in p for p in parts):
            return self.resolve_expr(exprs[0], element)
        resolved, edits, unresolved = [], [], []
        skipping = False
        for part in parts:
            source = part.get('expr', '')
            if skipping:
                if re.search(r'endblock|@endsection|@show|\{\{-?\s*end\s*-?\}\}', source):
                    skipping = False
                continue
            if 'literal' in part and part.get('via') == 'const':
                const = part.get('const') or {}
                resolved.append(part['literal'])
                edits.append(value_field_record(part['literal'], 'source-literal',
                                                {'kind': 'literal', 'file': const.get('file', element['file']), 'pointer': const.get('pointer'),
                                    'via': 'const ' + const.get('name', ''), **{k: part[k] for k in SPAN_KEYS if k in part}}, 0.9))
            elif 'literal' in part:
                resolved.append(part['literal'])
            else:
                result = self.resolve_expr(part, element)
                if result['value'] is not None and 'template block' in (result['edit'] or {}).get('via', '') \
                        and re.search(r'\{%-?\s*block\b', source):
                    skipping = True  # the block's default body is replaced by the resolved override
                if result['value'] is not None:
                    resolved.append(result['value'])
                    edits.append(result)
                elif not re.fullmatch(r'\s*(?:\{%-?\s*(?:end\w*|else|block\s+\w+|endblock)\b.*|@(?:end)?\w+.*)', part.get('expr', '')):
                    unresolved.append(result)
        if not parts and element.get('text_literal'):
            return value_field_record(element['text_literal'], 'source-literal', edit_of(element), 0.8, via='descendant text')
        if resolved and not unresolved:
            value = norm_text(' '.join(resolved))
            if len(edits) == 1 and not any('literal' in p and p.get('via') != 'const' for p in parts):
                return edits[0] | {'value': value}
            return value_field_record(value, 'source-literal', (edits[0]['edit'] if edits else edit_of(element)), 0.8 if edits else 0.95,
                                      **({'composed_from': [e['edit'] for e in edits]} if edits else {}))
        if unresolved:
            primary = next((u for u in unresolved if u['edit']['kind'] in {'markdown', 'prop', 'cms'}), unresolved[0])
            partial = norm_text(' '.join(resolved)) or None
            return primary | ({'partial_literal': partial} if partial else {})
        return value_field_record(element.get('text_literal'), 'source-literal' if element.get('text_literal') else 'none', edit_of(element), 0.5)

    def attr_field(self, element, name):
        value = element['attrs'].get(name)
        if value is None:
            return None
        if 'literal' in value:
            return value_field_record(value['literal'], 'source-literal', edit_of(element, attr=name), 0.95)
        if value.get('flag'):
            return value_field_record('', 'source-literal', edit_of(element, attr=name), 0.9)
        return self.resolve_expr(value, element, attr=name)


def prop_name(source):
    """`{title}`, `{props.title}`, `{{ title }}`, `{this.props.title}`, `Astro.props.title`, `{$props.title}` -> title."""
    match = re.fullmatch(r'\s*\{\{?\s*(?:(?:this\.)?props\.|\$props\.|Astro\.props\.|data\.)?([A-Za-z_]\w*)\s*\}?\}\s*', source)
    if match and match.group(1) not in {'true', 'false', 'null', 'undefined', 'children'} | {'content'}:
        return match.group(1)
    if re.fullmatch(r'\s*\{\s*(?:props\.)?children\s*\}\s*', source):
        return 'children'
    return None


def front_matter_var(source):
    match = re.search(r'''\{\{-?\s*(page|site|\.Site|\.Params|\.?)\.?(title|description|Title|Description|summary|Summary)\b''', source)
    if not match:
        match = re.search(r'''\{\{-?\s*\.(Title|Description|Summary)\b''', source)
        return ('page', match.group(1).lower()) if match else None
    scope = match.group(1).lower()
    key = match.group(2).lower()
    if scope in {'site', '.site'}:
        return 'site', key
    return 'page', key


def static_url(source, ctx):
    for regex, prefix in STATIC_URL:
        match = regex.search(source)
        if match:
            if prefix == '/':
                return '/'
            value = match.group(1)
            if prefix and not value.startswith('/'):
                return prefix + value
            return value if value.startswith(('/', 'http', '#', 'mailto:', 'tel:')) else '/' + value
    named = NAMED_ROUTE.search(source)
    if named:
        name = next(g for g in named.groups() if g)
        if name in ctx.named_routes:
            route = ctx.named_routes[name]
            return route if route.startswith('/') else '/' + route
    match = re.search(r'''^\s*\{\s*['"`](/[^'"`$]*)['"`]\s*\}\s*$''', source)
    return match.group(1) if match else None


def imported_asset(source, element, ctx):
    match = re.fullmatch(r'\s*\{\s*([A-Za-z_$][\w$]*)(?:\.src)?\s*\}\s*', source)
    if not match:
        return None
    target = ctx.imports.get(element['file'], {}).get(match.group(1))
    if target and target in ctx.assets:
        return target
    if target and re.search(r'\.(?:png|jpe?g|gif|webp|avif|svg)$', target or ''):
        candidate = posixpath.normpath(posixpath.join(posixpath.dirname(element['file']), target))
        return candidate
    return None


def page_front_matter(source):
    match = re.match(r'\A---\s*\n(.*?)\n---', source, re.S)
    fields = {}
    if match:
        for number, line in enumerate(match.group(1).splitlines(), 2):
            pair = re.match(r'''^(\w+)\s*:\s*["']?(.*?)["']?\s*$''', line)
            if pair and pair.group(2):
                fields[pair.group(1).lower()] = (pair.group(2), number)
    toml = re.match(r'\A\+\+\+\s*\n(.*?)\n\+\+\+', source, re.S)
    if toml:
        for number, line in enumerate(toml.group(1).splitlines(), 2):
            pair = re.match(r'''^(\w+)\s*=\s*["'](.*?)["']\s*$''', line)
            if pair:
                fields[pair.group(1).lower()] = (pair.group(2), number)
    return fields
