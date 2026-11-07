"""Route seeds for SPAs without a router library: `location.pathname` comparisons / switches and nav-link arrays.

Pathname dispatch gives real routes (plus a soft-404 catch-all); nav arrays give seeds that the crawl confirms or refutes.
"""

from __future__ import annotations

import re
from pathlib import PurePosixPath

from seo_agents.codebase_exploration.source_code_analysis.source_parsing.element_index.module_and_template_resolution import load_aliases, resolve_module
from seo_agents.codebase_exploration.source_code_analysis.route_discovery.framework_route_adapters.route_rows_and_file_routing import TEST_PATH, route_row_record
from seo_agents.codebase_exploration.source_code_analysis.route_discovery.framework_route_adapters.source_bracket_matching import index_after_matching_bracket


DISPATCH_SOURCE = re.compile(r'''\b(?:window\.)?location\.pathname\b|\busePathname\s*\(\s*\)|\buseLocation\s*\(\s*\)\s*\.pathname|\$page\.url\.pathname|\brouter\.(?:pathname|asPath)\b''')


def _dispatch_names(source):
    names = set()
    for match in re.finditer(r'''(?:const|let|var)\s+(\w+)\s*=\s*([^;\n]*)''', source):
        if DISPATCH_SOURCE.search(match.group(2)):
            names.add(match.group(1))
    for match in re.finditer(r'''(?:const|let|var)\s*\{\s*([^}]*)\}\s*=\s*(?:useLocation\s*\(\s*\)|window\.location|location)''', source):
        for name in match.group(1).split(','):
            original, _, local = name.partition(':')
            if original.strip() == 'pathname':
                names.add((local or original).strip())
    return names


def _component_after(source, offset, path, files, aliases, imports):
    window = source[offset:offset + 160]
    match = re.match(r'''\s*(?:\)\s*)?(?:\?|&&|:|\breturn\b|=>)\s*\(?\s*<\s*([A-Z][\w.]*)''', window)
    if not match:
        return None
    name = match.group(1).split('.')[0]
    spec = imports.get(name)
    return (resolve_module(path, spec, files, aliases) if spec else path), name


def pathname_routes(files):
    """Routes from `path === '/about' ? <About/>`, `switch (pathname) { case '/x': }`, `path.startsWith('/blog/')`.

    PR #8 class of site: no router dependency, the app compares window.location.pathname. Each literal
    comparison is a static route; a startsWith/regex prefix becomes a `/prefix/:slug` template. A
    trailing fallback branch that renders "not found" is reported as a catch-all (soft-404 risk)."""
    aliases = load_aliases(files)
    rows = []
    for path in sorted(files):
        if PurePosixPath(path).suffix not in {'.js', '.jsx', '.ts', '.tsx', '.mjs', '.vue', '.svelte'} or TEST_PATH.search(path) or 'node_modules' in path:
            continue
        source = files[path]
        if not DISPATCH_SOURCE.search(source):
            continue
        names = _dispatch_names(source)
        subjects = '|'.join([re.escape(n) for n in sorted(names)] + [r'(?:window\.)?location\.pathname'])
        imports = {}
        for match in re.finditer(r'''import\s+(?:(\w+)|\{([^}]+)\})\s+from\s+['"]([^'"]+)['"]''', source):
            for name in ([match.group(1)] if match.group(1) else [n.split(' as ')[-1].strip() for n in match.group(2).split(',')]):
                imports[name] = match.group(3)
        lazies = re.finditer(r'''(?:const|let)\s+(\w+)\s*=\s*(?:React\.)?lazy\s*\(\s*\(\)\s*=>\s*import\s*\(\s*['"]([^'"]+)['"]''', source)
        imports.update({m.group(1): m.group(2) for m in lazies})
        line = lambda offset: source.count('\n', 0, offset) + 1
        found = []
        for match in re.finditer(r'''(?:\b(?:''' + subjects + r''')\s*===?\s*(['"`])(/[^'"`]*)\1|(['"`])(/[^'"`]*)\3\s*===?\s*(?:''' + subjects + r'''))''', source):
            url = match.group(2) or match.group(4)
            found.append((url, match.start(), _component_after(source, match.end(), path, files, aliases, imports), False))
        for switch in re.finditer(r'''\bswitch\s*\(\s*(?:''' + subjects + r''')\s*\)\s*\{''', source):
            body_end = index_after_matching_bracket(source, switch.end() - 1)
            for case in re.finditer(r'''\bcase\s+(['"`])(/[^'"`]*)\1\s*:''', source[switch.end():body_end]):
                offset = switch.end() + case.end()
                found.append((case.group(2), switch.end() + case.start(), _component_after(source, offset, path, files, aliases, imports), False))
            if re.search(r'\bdefault\s*:', source[switch.end():body_end]):
                rows.append(route_row_record('/*', path, 'pathname-switch', kind='not-found', catch_all=True, line=line(switch.start())))
        for match in re.finditer(r'''\b(?:''' + subjects + r''')\s*\.\s*startsWith\s*\(\s*(['"`])(/[^'"`]+)\1\s*\)''', source):
            prefix = match.group(2)
            if prefix.endswith('/'):
                found.append((prefix.rstrip('/') + '/:slug', match.start(), _component_after(source, match.end(), path, files, aliases, imports), True))
        for match in re.finditer(r'''\b(?:''' + subjects + r''')\s*\.\s*match\s*\(\s*/\^((?:\\/[\w\-]+)+)\\/''', source):
            found.append((match.group(1).replace('\\/', '/') + '/:slug', match.start(), None, True))
        for url, offset, target, dynamic in found:
            if re.search(r'\.(?:\w{2,4})$', url) and not url.endswith(('.html', '.htm')):
                continue  # asset paths compared against pathname are not pages
            file, component = target if target else (path, None)
            extra = {'entry_component': component} if component else {}
            rows.append(route_row_record(url, file or path, 'pathname-switch', line=line(offset), declared_in=path, **extra))
        if found and re.search(r'''(?i)not\s*found|\b404\b|NotFound''', source):
            rows.append(route_row_record('/*', path, 'pathname-switch', kind='not-found', catch_all=True,
                            line=line(found[-1][1]),
                            note='Unknown paths render a client-side "not found" view with HTTP 200 (soft 404) unless the host returns 404.'))
    return rows


NAV_ARRAY = re.compile(r'''(?:const|let|var)\s+(\w+)\s*(?::\s*[\w<>\[\]{}:;,\s]+?)?=\s*(?=\[)''')
NAV_KEY = re.compile(r'''\b(?:href|path|to|url|link|route|slug)\s*:\s*(['"`])(/[^'"`\s]*)\1''')


def nav_literal_routes(files):
    """Internal URLs from nav arrays (`[{label:'About', href:'/about'}]`) that a component maps into
    <a href>/<Link to>. These are seeds (PR #8 PageRail.jsx), confirmed or refuted by the crawl."""
    rows = []
    for path in sorted(files):
        if PurePosixPath(path).suffix not in {'.js', '.jsx', '.ts', '.tsx', '.mjs', '.vue', '.svelte', '.astro'} or TEST_PATH.search(path) or 'node_modules' in path:
            continue
        source = files[path]
        if not re.search(r'''\bhref\s*=\s*\{|\bto\s*=\s*\{|:href\s*=|:to\s*=|href=\{[^}]*\}''', source):
            continue
        for match in NAV_ARRAY.finditer(source):
            name = match.group(1)
            if not re.search(r'\b' + re.escape(name) + r'\s*\.\s*map\s*\(|v-for\s*=\s*"[^"]*\bin\s+' + re.escape(name) + r'\b|\{#each\s+' + re.escape(name) + r'\b', source):
                continue
            start = match.end()
            body = source[start:index_after_matching_bracket(source, start, '[]')]
            for key in NAV_KEY.finditer(body):
                url = key.group(2).split('#', 1)[0].split('?', 1)[0]
                if not url or url.startswith('//') or re.search(r'\.(?:png|jpe?g|gif|svg|webp|pdf|ico|xml|txt|json|js|css)$', url, re.I):
                    continue
                rows.append(route_row_record(url, None, 'nav-literal', line=source.count('\n', 0, start + key.start()) + 1,
                                declared_in=path, discovered_by='nav-literal'))
    return rows
