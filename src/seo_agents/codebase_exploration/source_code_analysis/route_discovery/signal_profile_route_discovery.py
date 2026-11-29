"""Route discovery from the framework-agnostic routes profile (`profiles/routes.json`).

Two sources, both checked for every repository:

1. File-system conventions: a path regex per framework adapter (Next app/pages,
   SvelteKit, Remix flat routes, Nuxt/Astro pages, Shopify theme templates,
   WordPress classic + block template hierarchy, Ghost, Hugo, Jekyll, server
   template/view folders, plain HTML/PHP). A convention can be gated on a marker
   path (`requires_path`) and can map a captured template name to a public URL
   pattern (`route_map`, `route_template`).
2. Code declarations: router configs and server handlers. Nested React Router
   `<Route>` trees, `children: [...]` route objects (React Router, Vue Router,
   Angular), Django `include()` prefixes and Rails `namespace`/`resources` blocks
   are resolved by small structural parsers so child routes keep their parents (one module each in
   route_declaration_parsers/, chosen by the profile rule's `parser` key through DECLARED_ROUTE_PARSERS).

Every row: {route, kind, adapter, method, is_dynamic, source, ...}. Next.js
`basePath` and i18n locales from next.config are applied to Next routes.
Phases: _convention_routes (1) -> _declared_routes (2) -> _apply_next_config (3) -> sort.
"""

import re

from seo_agents.codebase_exploration.source_code_analysis.repository_snapshot.source_index import glob_match
from seo_agents.codebase_exploration.source_code_analysis.route_discovery.route_declaration_parsers.django_include_graph_parser import django_route_spans_by_file
from seo_agents.codebase_exploration.source_code_analysis.route_discovery.route_declaration_parsers.jsx_route_parser import parse_jsx_routes
from seo_agents.codebase_exploration.source_code_analysis.route_discovery.route_declaration_parsers.next_config_parser import next_config
from seo_agents.codebase_exploration.source_code_analysis.route_discovery.route_declaration_parsers.rails_route_dsl_parser import rails_route_spans
from seo_agents.codebase_exploration.source_code_analysis.route_discovery.route_declaration_parsers.route_object_tree_parser import RouteObjectTreeParser
from seo_agents.codebase_exploration.source_code_analysis.route_discovery.route_declaration_parsers.route_path_joining import join_route
from seo_agents.codebase_exploration.source_code_analysis.signal_profiles.signal_profile_runner import signal_profile

DYNAMIC_SEGMENT = re.compile(r'\[|\]|(?:^|/):|\$|\{|\*|<\w')
NEXT_ADAPTERS = {'next-app', 'file-pages'}


def normalize_route(raw, dot_segments=False):
    route = raw.strip('/')
    if dot_segments:
        route = re.sub(r'\.(?![^\[]*\])', '/', route)
        route = re.sub(r'(^|/)\$(\w+)', r'\1:\2', route)
        route = re.sub(r'(^|/)\$$', r'\1*', route)
    parts = []
    for part in route.split('/'):
        if re.match(r'^\((?:\.{1,3}|\.\.\)\(\.\.)\)', part):
            return None  # Next intercepting route `(.)photo`: not a URL of its own
        if not part or re.fullmatch(r'\([^()]*\)', part) or part.startswith('@'):
            continue
        if dot_segments and part.startswith('_') and part != '_index':
            continue
        parts.append(part)
    if parts and parts[-1] in {'index', '_index', '+page', 'page'}:
        parts.pop()
    return '/' + '/'.join(parts)


def _convention_route(rule, match):
    groups = {k: v for k, v in match.groupdict().items() if v is not None}
    if rule.get('route_map') is not None:
        route = rule['route_map'].get(groups.get('name', ''), rule.get('route_default'))
        return route
    if rule.get('route_template'):
        values = dict(groups)
        if 'route' in values:
            normalized = normalize_route(values['route'], rule.get('dot_segments', False))
            if normalized is None:
                return None
            values['route'] = normalized.strip('/')
        try:
            route = rule['route_template'].format(**values)
        except (KeyError, IndexError):
            return None
        route = re.sub(r'/+', '/', route)
        return route.rstrip('/') or '/'
    if 'route' in groups:
        return normalize_route(groups['route'], rule.get('dot_segments', False))
    return rule.get('route_default')


def _row(index, route, kind, adapter, method, source, **extra):
    return {'route': route, 'kind': kind, 'adapter': adapter, 'method': method,
            'is_dynamic': bool(DYNAMIC_SEGMENT.search(route)), 'source': source, **extra}


# ------------------------------------------------------------------ discovery
def _convention_routes(index, profile):
    """Phase 1: file-system conventions; the first (most specific) matching convention claims a path."""
    all_paths = set(index.files) | set(index.assets) | {row['path'] for row in index.snapshot.get('inventory', [])}
    gate_cache = {}

    def gated(rule):
        pattern = rule.get('requires_path')
        if not pattern:
            return True
        if pattern not in gate_cache:
            regex = re.compile(pattern)
            gate_cache[pattern] = any(regex.search(p) for p in all_paths)
        return gate_cache[pattern]

    routes, claimed = [], set()
    for rule in profile['conventions']:
        if not gated(rule):
            continue
        pattern = re.compile(rule['pattern'])
        exclude = re.compile(rule['exclude']) if rule.get('exclude') else None
        for path in index.paths():
            if path in claimed:
                continue  # first (most specific) convention wins
            match = pattern.match(path)
            if not match:
                continue
            raw = match.groupdict().get('route')
            if exclude and exclude.search((raw if raw is not None else match.groupdict().get('name') or path).strip('/')):
                continue
            route = _convention_route(rule, match)
            if route is None:
                continue
            claimed.add(path)
            extra = {}
            if match.groupdict().get('variant'):
                extra['template_variant'] = match.group('variant').lstrip('.')
            routes.append(_row(index, route, rule['kind'], rule['adapter'], 'file-system-convention',
                               index.evidence_lines('route-file', path, 1, len(index.lines(path)), route=route, route_kind=rule['kind']),
                               **extra))
    return routes


def _jsx_route_matches(index, path, text, rule, regex, shared):
    return [(s, e, r, rule['kind']) for s, e, r in parse_jsx_routes(text)]


def _object_route_matches(index, path, text, rule, regex, shared):
    return [(s, e, r, rule['kind']) for s, e, r in RouteObjectTreeParser(text).route_spans()]


def _django_url_matches(index, path, text, rule, regex, shared):
    """Django urls.py spans; the include() graph is resolved once per run (cached in `shared`)."""
    if 'django_route_spans_by_file' not in shared:
        shared['django_route_spans_by_file'] = django_route_spans_by_file(
            index, [p for p in index.paths() if glob_match(p, rule['glob'])])
    return [(s, e, r, 'route-prefix' if inc else rule['kind'])
            for s, e, r, inc in shared['django_route_spans_by_file'].get(path, [])]


def _rails_route_matches(index, path, text, rule, regex, shared):
    return [(s, e, r, rule['kind']) for s, e, r in rails_route_spans(text)]


def _regex_route_matches(index, path, text, rule, regex, shared):
    """Default: the rule's own regex (group 1 = route); `resource` rules also add the `/{param}` member route."""
    matches = []
    for match in regex.finditer(text):
        value = match.group(1).strip()
        route = value if value.startswith(('/', '*', '^')) else '/' + value
        matches.append((match.start(), match.end(), route, rule['kind']))
        if rule.get('resource'):
            param = '{' + value.strip('/').split('/')[-1].split('.')[-1].rstrip('s') + '}'
            matches.append((match.start(), match.end(), route.rstrip('/') + '/' + param, rule['kind']))
    return matches


# Declaration parsers by the profile rule's `parser` key: the one place to add a router syntax (Open/Closed).
# A rule without a known `parser` uses its own regex (_regex_route_matches). Every parser returns
# [(start, end, route, kind)] for one file.
DECLARED_ROUTE_PARSERS = {
    'jsx-routes': _jsx_route_matches,
    'object-routes': _object_route_matches,
    'django-urls': _django_url_matches,
    'rails-routes': _rails_route_matches,
}


def _declared_routes(index, profile):
    """Phase 2: code declarations (router configs, server handlers), deduplicated per (path, route, kind)."""
    routes, seen = [], set()
    shared = {}   # per-run caches shared by the parsers (the Django include graph)
    for rule in profile['declarations']:
        regex = re.compile(rule['regex'], re.M)
        requires = re.compile(rule['requires']) if rule.get('requires') else None
        route_matches = DECLARED_ROUTE_PARSERS.get(rule.get('parser'), _regex_route_matches)
        for path in index.paths():
            if not glob_match(path, rule['glob']):
                continue
            text = index.files[path]
            if requires and not requires.search(text):
                continue
            matches = route_matches(index, path, text, rule, regex, shared)
            for start, end, route, kind in matches:
                key = (path, route, kind)
                if key in seen:
                    continue
                seen.add(key)
                routes.append(_row(index, route, kind, rule['adapter'], 'code-declaration',
                                   index.evidence('route-declaration', path, start, end, route=route, route_kind=kind)))
    return routes


def _apply_next_config(routes, config):
    """Phase 3: next.config basePath and i18n locales rewrite Next routes in place."""
    if config and (config['base_path'] or config['locales']):
        for row in routes:
            if row['adapter'] not in NEXT_ADAPTERS:
                continue
            row['file_route'] = row['route']
            if config['base_path']:
                row['route'] = join_route(config['base_path'], row['route'].lstrip('/')) if row['route'] != '/' else config['base_path'] or '/'
            if config['locales']:
                row['locale_variants'] = [join_route(config['base_path'] + '/' + locale, row['file_route'].lstrip('/'))
                                          for locale in config['locales'] if locale != config['default_locale']]
            row['route_config'] = config['file']


def discover_routes(index):
    profile = signal_profile('routes')['profile']
    routes = _convention_routes(index, profile) + _declared_routes(index, profile)
    _apply_next_config(routes, next_config(index))
    routes.sort(key=lambda r: (r['kind'] not in {'page', 'content-page'}, r['route'], r['source']['location']['file']))
    return routes


class RouteDiscoveryTool:
    """Tool: generic route discovery (file conventions, JSX/object routers, Django/Rails, next.config)."""

    name = 'route_discovery'

    def discover(self, index):
        return discover_routes(index)
