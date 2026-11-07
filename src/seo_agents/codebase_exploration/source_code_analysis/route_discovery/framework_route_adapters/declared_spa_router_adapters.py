"""Route adapter for code-declared SPA routers: React Router, Vue Router, Angular, Solid / Preact routers.

Reads route objects (`{ path, children: [...] }`) and <Route> JSX with tree-sitter, including nested children and
route constants; an unresolvable `path:` becomes a `gap` row instead of being dropped. Angular routes are then
pointed at the component's `templateUrl`.
"""

from __future__ import annotations

import posixpath
import re
from pathlib import PurePosixPath

from seo_agents.codebase_exploration.source_code_analysis.source_parsing.element_index.module_and_template_resolution import load_aliases, resolve_module
from seo_agents.codebase_exploration.source_code_analysis.source_parsing.element_index.tree_sitter_parser_cache import PROCESS_TREE_SITTER_PARSER_CACHE
from seo_agents.codebase_exploration.source_code_analysis.route_discovery.framework_route_adapters.route_rows_and_file_routing import TEST_PATH, route_row_record
from seo_agents.codebase_exploration.source_code_analysis.route_discovery.framework_route_adapters.route_constant_resolution import module_constants, resolve_route_expression


ROUTER_KEYS = ('element', 'component', 'Component', 'lazy', 'loadComponent', 'loadChildren', 'children', 'redirectTo',
               'redirect', 'index', 'errorElement', 'loader', 'components')


ROUTER_SOURCE_SUFFIXES = {'.js', '.jsx', '.ts', '.tsx', '.mjs', '.vue'}
ROUTER_API_MARKER = re.compile(r'createBrowserRouter|createHashRouter|createRouter|useRoutes|<Route\b|RouterModule|provideRouter|'
                               r'Routes\s*=|RouteObject|RouteRecordRaw|VueRouter|new Router\(|<Router\b')


def spa_routes(files, adapter_name='spa-router'):
    """React Router / Vue Router / Angular / Solid route objects and <Route> JSX, with nesting.

    Steps per file (sorted): skip non-router sources -> take the script code (a .vue file's <script>) ->
    SpaRouterFileReader walks its syntax tree and appends route and gap rows."""
    aliases = load_aliases(files)
    rows = []
    for path in sorted(files):
        if not is_router_source(path, files[path]):
            continue
        script = router_script_code(path, files[path])
        if script is None:
            continue
        code, offset, language = script
        SpaRouterFileReader(path, files, aliases, adapter_name, code, offset, language, rows).read_routes()
    return rows


def is_router_source(path, source):
    """A JS / TS / Vue source file (not a test, not node_modules) that mentions a router API."""
    suffix = PurePosixPath(path).suffix
    if suffix not in ROUTER_SOURCE_SUFFIXES or TEST_PATH.search(path) or 'node_modules' in path:
        return False
    return bool(ROUTER_API_MARKER.search(source))


def router_script_code(path, source):
    """(code, line offset, tree-sitter language) of the file's script; None for a .vue file without <script>."""
    suffix = PurePosixPath(path).suffix
    if suffix == '.vue':
        match = re.search(r'<script[^>]*>(.*?)</script>', source, re.S)
        if not match:
            return None
        return match.group(1), source[:match.start(1)].count('\n'), 'ts'
    return source, 0, 'tsx' if suffix == '.tsx' else 'ts' if suffix == '.ts' else 'js'


class SpaRouterFileReader:
    """Reads the routes of one router source file: route-object arrays and <Route> JSX, nested, into `rows`.

    walk() finds route tables and <Route> elements anywhere in the syntax tree; visit_object() / visit_jsx() read
    one route (path, component file, children) and recurse into its children. An unresolvable path is a gap row.
    parser_cache supplies the tree-sitter parser (default: PROCESS_TREE_SITTER_PARSER_CACHE, shared by the process)."""

    def __init__(self, path, files, aliases, adapter_name, code, offset, language, rows, parser_cache=None):
        self.path, self.files, self.aliases, self.adapter_name = path, files, aliases, adapter_name
        self.offset, self.rows = offset, rows
        self.parser_cache = parser_cache if parser_cache is not None else PROCESS_TREE_SITTER_PARSER_CACHE
        self.data = code.encode()
        self.tree = self.parser_cache.parser_for(language).parse(self.data).root_node
        self.constants = None  # route constants of this module and its imports, read on first need
        self.imports = {}
        for match in re.finditer(r'''import\s+(?:(\w+)|\{([^}]+)\})\s+from\s+['"]([^'"]+)['"]''', code):
            names = [match.group(1)] if match.group(1) else [n.split(' as ')[-1].strip() for n in match.group(2).split(',')]
            for name in names:
                self.imports[name] = match.group(3)
        self.lazies = {m.group(1): m.group(2) for m in re.finditer(
            r'''(?:const|let)\s+(\w+)\s*=\s*(?:React\.)?lazy\s*\(\s*\(\)\s*=>\s*import\s*\(\s*['"]([^'"]+)['"]''', code)}

    def read_routes(self):
        """Append every route (and gap) row of this file to `rows`."""
        self.walk(self.tree)

    def text(self, node):
        return self.data[node.start_byte:node.end_byte].decode('utf-8', 'replace')

    def route_value(self, node):
        """String literal, or a route constant (P.ABOUT, ROUTES.blog, `${BASE}/x`) resolved from this module or its imports."""
        if node.type == 'string':
            return self.text(node)[1:-1]
        if self.constants is None:
            self.constants = module_constants(self.path, self.files, self.aliases)
        return resolve_route_expression(self.text(node), self.constants)

    def gap(self, node, expression):
        """Record an unresolvable route path as a gap row (not silently dropped)."""
        self.rows.append(route_row_record('/', self.path, self.adapter_name, kind='gap', gap='unresolved-route-path', expression=expression[:120],
                             line=node.start_point.row + 1 + self.offset, declared_in=self.path))

    def component_file(self, value):
        """The file of the component a route renders: dynamic import, lazy() / imported name, or this file."""
        if value is None:
            return None
        raw = self.text(value)
        spec = None
        dynamic = re.search(r'''import\s*\(\s*['"]([^'"]+)['"]''', raw)
        if dynamic:
            spec = dynamic.group(1)
        else:
            name = re.search(r'<\s*([A-Z][\w.]*)', raw) or re.fullmatch(r'\s*([A-Z]\w*)\s*', raw)
            if name:
                head = name.group(1).split('.')[0]
                spec = self.lazies.get(head) or self.imports.get(head)
                if spec is None:
                    return self.path  # same-file component
        return resolve_module(self.path, spec, self.files, self.aliases) if spec else None

    def prop(self, obj, name):
        """The value node of key `name` in an object literal node, else None."""
        for pair in obj.named_children:
            if pair.type == 'pair':
                key = pair.child_by_field_name('key')
                if key is not None and self.text(key).strip('\'"') == name:
                    return pair.child_by_field_name('value')
        return None

    def visit_object(self, obj, prefix):
        """One route object `{ path, element|component|..., children }` under `prefix`."""
        prop = self.prop
        path_node = prop(obj, 'path')
        children = prop(obj, 'children')
        index_node = prop(obj, 'index')
        here = prefix
        if path_node is not None:
            segment = self.route_value(path_node)
            if segment is None:
                self.gap(path_node, self.text(path_node))  # recorded, not silently dropped
                return
            here = segment if segment.startswith('/') else (prefix.rstrip('/') + '/' + segment)
        elif index_node is None and children is None:
            return
        target = self.component_file(prop(obj, 'element') or prop(obj, 'component') or prop(obj, 'Component')
                                     or prop(obj, 'loadComponent') or prop(obj, 'lazy'))
        redirect = prop(obj, 'redirect') or prop(obj, 'redirectTo') or prop(obj, 'loader')
        if (path_node is not None or index_node is not None) and target and not (redirect is not None and target is None):
            if '**' not in here and here != '*':
                self.rows.append(route_row_record(here or '/', target, self.adapter_name, line=obj.start_point.row + 1 + self.offset, declared_in=self.path))
        if children is not None and children.type == 'array':
            for child in children.named_children:
                if child.type == 'object':
                    self.visit_object(child, here or '/')

    def visit_jsx(self, node, prefix):
        """One JSX element: a <Route path element> adds a row; its children are visited under the route's path."""
        text = self.text
        opening = node.child_by_field_name('open_tag') if node.type == 'jsx_element' else node
        name = opening.child_by_field_name('name') if opening is not None else None
        here = prefix
        if name is not None and text(name) == 'Route':
            attrs = {}
            for attribute in opening.named_children:
                if attribute.type == 'jsx_attribute' and attribute.named_children:
                    key = text(attribute.named_children[0])
                    attrs[key] = attribute.named_children[1] if len(attribute.named_children) > 1 else None
            path_value = attrs.get('path')
            if path_value is not None:
                inner = path_value.named_children[0] if path_value.type == 'jsx_expression' and path_value.named_children else path_value
                segment = self.route_value(inner)
                if segment is None:
                    self.gap(path_value, text(path_value))
                    path_value = None
                else:
                    here = segment if segment.startswith('/') else prefix.rstrip('/') + '/' + segment
            target = self.component_file(attrs.get('element') or attrs.get('component') or attrs.get('Component'))
            if (path_value is not None or 'index' in attrs) and target and '*' not in here:
                self.rows.append(route_row_record(here or '/', target, self.adapter_name, line=opening.start_point.row + 1 + self.offset, declared_in=self.path))
        for child in node.named_children:
            if child.type in {'jsx_element', 'jsx_self_closing_element'}:
                self.visit_jsx(child, here)
            else:
                self.walk(child, here)

    def walk(self, node, prefix='/'):
        """Depth-first search for <Route> JSX and route tables (arrays of route objects)."""
        if node.type in {'jsx_element', 'jsx_self_closing_element'}:
            self.visit_jsx(node, prefix)
            return
        if node.type == 'array':
            objects = [c for c in node.named_children if c.type == 'object']
            # A route table, not any array of {path}: `{path: '/api/v1'}` alone is not a route.
            if objects and any(self.prop(o, 'path') is not None for o in objects) and any(
                    self.prop(o, key) is not None for o in objects for key in ROUTER_KEYS):
                for obj in objects:
                    self.visit_object(obj, prefix)
                return
        for child in node.named_children:
            self.walk(child, prefix)


ANGULAR_TEMPLATE = re.compile(r'''templateUrl\s*:\s*['"]([^'"]+)['"]''')


def angular_template(files, component_file):
    if component_file is None or not component_file.endswith('.ts'):
        return component_file
    match = ANGULAR_TEMPLATE.search(files.get(component_file, ''))
    if match:
        candidate = posixpath.normpath(posixpath.join(posixpath.dirname(component_file), match.group(1)))
        if candidate in files:
            return candidate
    return component_file
