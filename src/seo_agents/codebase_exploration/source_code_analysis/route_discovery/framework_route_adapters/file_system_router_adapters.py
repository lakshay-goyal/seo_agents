"""Route adapters for file-system routers: Next (app + pages, basePath, i18n), Nuxt, SvelteKit, Astro, Remix / React Router 7.

Solid Start and Qwik City use the generic `file_routes` directly in the registry (framework_route_adapter_factory.py).
"""

from __future__ import annotations

import posixpath
import re

from seo_agents.codebase_exploration.source_code_analysis.route_discovery.framework_route_adapters.route_rows_and_file_routing import I18N_PARAMS, TEST_PATH, file_routes, framework_marker_root_directories, route_row_record


def next_routes(files):
    rows = []
    for root in framework_marker_root_directories(files, r'(?:^|/)next\.config\.[cm]?[jt]s$|(?:^|/)package\.json$'):
        base_path = ''
        for name in ('next.config.js', 'next.config.mjs', 'next.config.ts', 'next.config.cjs'):
            match = re.search(r'''basePath\s*:\s*['"]([^'"]+)['"]''', files.get(root + name, ''))
            if match:
                base_path = match.group(1)
        locales = next_locales(files, root)
        for app in (root + 'app/', root + 'src/app/'):
            for r in file_routes(files, app, {'.tsx', '.jsx', '.ts', '.js', '.mdx', '.md'}, 'next-app', page_file='page'):
                url = (base_path + r['url']).rstrip('/') or '/'
                param = next((n for n in re.findall(r'\[(\w+)\]', url) if n.lower() in I18N_PARAMS), None)
                extra = {'i18n_param': param, 'locales': locales} if param else {}
                rows.append({**r, 'url': url, **extra})
        for pages in (root + 'pages/', root + 'src/pages/'):
            for r in file_routes(files, pages, {'.tsx', '.jsx', '.ts', '.js', '.mdx', '.md'}, 'next-pages',
                                 skip=(r'_app|_document|_error|api(?:/.*)?|404|500|_middleware',)):
                if not r['template'].startswith(app):
                    rows.append({**r, 'url': (base_path + r['url']).rstrip('/') or '/'})
    return rows


def next_locales(files, root=''):
    """Locales declared for App Router i18n (middleware / next-intl routing / i18n config) or next.config."""
    for name in ('middleware.ts', 'middleware.js', 'src/middleware.ts', 'src/middleware.js', 'i18n/routing.ts',
                 'src/i18n/routing.ts', 'i18n.ts', 'src/i18n.ts', 'i18n-config.ts', 'i18n.config.ts',
                 'next-i18next.config.js', 'next.config.js', 'next.config.mjs', 'next.config.ts'):
        match = re.search(r'''\blocales\s*:\s*\[([^\]]*)\]''', files.get(root + name, ''))
        if match:
            found = re.findall(r'''['"`]([A-Za-z]{2,3}(?:[-_][A-Za-z0-9]{2,4})?)['"`]''', match.group(1))
            if found:
                return found
    return []


def nuxt_routes(files):
    rows = []
    for base in ('pages/', 'src/pages/', 'app/pages/'):
        rows += file_routes(files, base, {'.vue'}, 'nuxt-pages')
    return rows


def sveltekit_routes(files):
    return file_routes(files, 'src/routes/', {'.svelte'}, 'sveltekit', page_file='+page')


def astro_routes(files):
    rows = []
    for root in framework_marker_root_directories(files, r'(?:^|/)astro\.config\.[cm]?[jt]s$'):
        rows += file_routes(files, root + 'src/pages/', {'.astro', '.md', '.mdx', '.html'}, 'astro-pages', skip=(r'404|500',))
    return rows


def remix_routes(files):
    """Remix v2 / React Router 7 flat routes (`blog.$slug.tsx`, `blog.$slug/route.tsx`) and Remix v1
    nested folders (`routes/blog/$slug.tsx`, `routes/blog/index.tsx`, `__layout` pathless dirs)."""
    rows = []
    route_dirs = {posixpath.dirname(p) for p in files if re.match(r'^app/routes/.+/route\.(?:tsx|jsx|ts|js|mdx)$', p)}
    for path in sorted(files):
        match = re.match(r'^app/routes/(.+?)\.(?:tsx|jsx|ts|js|mdx|md)$', path)
        if not match or TEST_PATH.search(path):
            continue
        relative = match.group(1)
        directory = posixpath.dirname(path)
        if relative.endswith('/route'):
            relative = relative[:-len('/route')]  # v2 folder route
        elif directory in route_dirs or any(directory.startswith(d + '/') for d in route_dirs):
            continue  # colocated module inside a v2 folder route, not a route of its own
        if re.match(r'^(?:api|resources)(?:[./]|$)', relative) or relative.endswith('[.]xml'):
            continue
        segments = []
        for part in relative.split('/'):
            for segment in re.split(r'\.(?![^\[]*\])', part):
                optional = bool(re.fullmatch(r'\(.+\)', segment))
                segment = segment[1:-1] if optional else segment
                if segment in {'_index', 'index'} or (segment.startswith('_') and len(segment) > 1):
                    continue  # index route / pathless layout (v2 `_auth`, v1 `__auth`)
                segment = segment.rstrip('_') or segment  # `blog_` opts out of the parent layout, not the URL
                segment = re.sub(r'\[(.+?)\]', r'\1', segment)  # escaped literal: [.]xml
                if segment.startswith('$'):
                    segment = ':' + segment[1:] if segment != '$' else '*'
                segments.append(segment + ('?' if optional else ''))
        if '*' in segments:
            rows.append(route_row_record('/'.join(segments), path, 'remix-flat-routes', kind='not-found', catch_all=True))
            continue
        rows.append(route_row_record('/'.join(segments), path, 'remix-flat-routes'))
    return rows
