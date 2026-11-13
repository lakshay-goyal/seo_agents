"""Page composition: the files that make up one page (layouts, template, what it pulls in) and framework layout chains.

Used by the site model's source lens and route adapters to scope one page's elements.
"""

from __future__ import annotations

from collections import defaultdict
from pathlib import PurePosixPath

from seo_agents.codebase_exploration.source_code_analysis.source_parsing.element_index.module_and_template_resolution import theme_root


def composition_edges(index):
    """{file: the files it pulls in}: resolved refs first, then component usages, in index order."""
    edges = defaultdict(list)
    for ref in index['refs']:
        if ref.get('resolved') and ref['resolved'] != ref['file']:
            edges[ref['file']].append(ref['resolved'])
    for element in index['elements']:
        if element.get('component_ref'):
            edges[element['file']].append(element['component_ref'])
    return edges


def page_composition(index, template, *, layouts=(), exclude=(), max_files=80, max_depth=8, edges=None):
    """Files composing one page: layouts first, then the template and what it pulls in (BFS order).

    `exclude` stops the walk at other routes' templates, so a router shell that imports
    every page (SPA main.jsx / App.vue) does not leak sibling pages into this one.
    `edges` is composition_edges(index), for a caller that composes many pages of one index (computing it walks
    the whole index); default: computed here.
    """
    exclude = set(exclude) - {template}
    if edges is None:
        edges = composition_edges(index)
    order, seen = [], set()
    queue = [(file, 0) for file in list(layouts) + [template]]
    while queue and len(order) < max_files:
        file, depth = queue.pop(0)
        if file in seen or file in exclude:
            continue
        seen.add(file)
        order.append(file)
        if depth < max_depth:
            queue.extend((child, depth + 1) for child in dict.fromkeys(edges.get(file, [])) if child not in seen)
    return order


def layout_chain(template, files, fingerprint=None):
    """Framework layout shells that wrap a page template (outermost first)."""
    chain = []
    parts = PurePosixPath(template).parts
    family = (fingerprint or {}).get('primary')
    # Next app router / SvelteKit / Nuxt nested layouts by directory ancestry.
    for index in range(len(parts)):
        directory = '/'.join(parts[:index])
        for name in ('layout.tsx', 'layout.jsx', 'layout.ts', 'layout.js', '+layout.svelte', 'template.tsx'):
            candidate = (directory + '/' if directory else '') + name
            if candidate in files and candidate != template:
                chain.append(candidate)
    shells = {
        'next': ['pages/_app.tsx', 'pages/_app.jsx', 'pages/_app.js', 'src/pages/_app.tsx', 'src/pages/_app.jsx', 'src/pages/_app.js',
                 'pages/_document.tsx', 'pages/_document.js', 'src/pages/_document.tsx'],
        'nuxt': ['app.vue', 'layouts/default.vue', 'src/app.vue', 'src/layouts/default.vue'],
        'sveltekit': ['src/app.html'],
        'remix': ['app/root.tsx', 'app/root.jsx'],
        'gatsby': ['src/components/layout.js', 'src/components/layout.tsx', 'src/components/Layout.tsx'],
        'react-spa': ['index.html', 'src/main.tsx', 'src/main.jsx', 'src/index.tsx', 'src/index.jsx', 'src/App.tsx', 'src/App.jsx', 'public/index.html'],
        'vue-spa': ['index.html', 'src/main.ts', 'src/main.js', 'src/App.vue', 'public/index.html'],
        'svelte-spa': ['index.html', 'src/main.ts', 'src/main.js', 'src/App.svelte', 'public/index.html'],
        'preact-spa': ['index.html', 'src/main.tsx', 'src/index.tsx', 'src/app.tsx'],
        'angular': ['src/index.html', 'src/app/app.component.html'],
        'shopify-theme': [theme_root(template) + 'layout/theme.liquid'],
        'hugo': ['layouts/_default/baseof.html'],
        'rails': ['app/views/layouts/application.html.erb'],
        'django': [],
    }
    for candidate in shells.get(family, []):
        if candidate in files and candidate != template and candidate not in chain:
            chain.append(candidate)
    if family == 'shopify-theme':
        root = theme_root(template)
        for group in ('header-group', 'footer-group'):
            candidate = root + 'sections/' + group + '.json'
            if candidate in files:
                chain.append(candidate)
    return chain
