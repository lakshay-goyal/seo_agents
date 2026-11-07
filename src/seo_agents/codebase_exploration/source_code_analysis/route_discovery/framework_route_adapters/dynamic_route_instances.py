"""Concrete URLs for dynamic routes (`/blog/[slug]`): static-params generators, content folders and data-driven links."""

from __future__ import annotations

import re
from pathlib import PurePosixPath

from seo_agents.codebase_exploration.source_code_analysis.source_parsing.element_index.module_and_template_resolution import load_aliases, resolve_module
from seo_agents.codebase_exploration.source_code_analysis.route_discovery.framework_route_adapters.route_rows_and_file_routing import TEST_PATH, route_row_record
from seo_agents.codebase_exploration.source_code_analysis.route_discovery.framework_route_adapters.page_front_matter import parse_front_matter
from seo_agents.codebase_exploration.source_code_analysis.route_discovery.framework_route_adapters.source_bracket_matching import index_after_matching_bracket


MAPPED_LINK = re.compile(r'''(\w+)\s*\.\s*map\s*\(\s*(?:async\s*)?\(?\s*(\w+)\s*(?:,\s*\w+\s*)?\)?\s*=>''')


def data_link_instances(files):
    """Concrete URLs from links built over local data: `posts.map(p => <a href={`/blog/${p.slug}`}>)` with `posts`
    imported from JSON or declared as a literal array. These instantiate dynamic templates (/blog/:slug)."""
    aliases = None
    rows = []
    for path in sorted(files):
        if PurePosixPath(path).suffix not in {'.js', '.jsx', '.ts', '.tsx', '.vue', '.svelte', '.astro'} or TEST_PATH.search(path) or 'node_modules' in path:
            continue
        source = files[path]
        if '${' not in source or '.map' not in source:
            continue
        for mapped in MAPPED_LINK.finditer(source):
            array, item = mapped.group(1), mapped.group(2)
            window = source[mapped.end():mapped.end() + 600]
            link = re.search(r'''(?:href|to|:href|:to)\s*=\s*\{?\s*`(/[^`$]*)\$\{\s*''' + re.escape(item) + r'''\.(\w+)\s*\}([^`]*)`''', window)
            if not link:
                continue
            if aliases is None:
                aliases = load_aliases(files)
            for value in _array_field_values(files, path, array, link.group(2), aliases)[:500]:
                url = link.group(1) + value + link.group(3)
                rows.append(route_row_record(url, None, 'data-link', line=source.count('\n', 0, mapped.end() + link.start()) + 1,
                                declared_in=path, discovered_by='data-link'))
    return rows


GENERATOR_FUNCTION = re.compile(r'''(?:export\s+)?(?:async\s+)?function\s+(generateStaticParams|getStaticPaths|entries|getStaticProps)\s*\(|'''
                                r'''(?:export\s+)?const\s+(generateStaticParams|getStaticPaths|entries|staticPaths)\s*(?::[^=]+)?=\s*(?:async\s*)?\([^)]*\)\s*=>\s*''')


def _generator_bodies(source):
    for match in GENERATOR_FUNCTION.finditer(source):
        start = source.find('{', match.end() - 1) if match.group(1) else match.end()
        if start < 0:
            continue
        if source[start] == '{':
            yield source[start:index_after_matching_bracket(source, start)]
        elif source[start] == '(':
            yield source[start:index_after_matching_bracket(source, start, '()')]
        else:  # concise arrow body: up to the end of the statement
            end = source.find('\n\n', start)
            yield source[start:end if end > 0 else len(source)]


def _array_field_values(files, template, array_name, field_name, aliases):
    """Values of `field` for each item of an array imported from JSON/a module, or declared in the same file."""
    import json
    source = files.get(template, '')
    spec = re.search(r'''import\s+(?:\{[^}]*\b''' + re.escape(array_name) + r'''\b[^}]*\}|''' + re.escape(array_name) +
                     r''')\s+from\s+['"]([^'"]+)['"]|(?:const|let|var)\s+''' + re.escape(array_name) +
                     r'''\s*=\s*require\s*\(\s*['"]([^'"]+)['"]''', source)
    candidates = []
    if spec:
        target = resolve_module(template, spec.group(1) or spec.group(2), files, aliases)
        if target and target.endswith('.json'):
            try:
                data = json.loads(files[target])
            except (KeyError, ValueError):
                data = None
            if isinstance(data, dict):  # {posts: [...]} or a keyed map
                data = data.get(array_name) or next((v for v in data.values() if isinstance(v, list)), None)
            if isinstance(data, list):
                return [str(item[field_name]) for item in data if isinstance(item, dict) and isinstance(item.get(field_name), (str, int))]
            return []
        if target:
            candidates.append(files.get(target, ''))
    candidates.append(source)
    for text in candidates:
        declared = re.search(r'''(?:export\s+)?(?:const|let|var)\s+''' + re.escape(array_name) + r'''\s*(?::[^=]+)?=\s*(?=\[)''', text)
        if declared:
            body = text[declared.end():index_after_matching_bracket(text, declared.end(), '[]')]
            return re.findall(r'''\b''' + re.escape(field_name) + r'''\s*:\s*['"]([\w\-.~%]+)['"]''', body)
    return []


def static_params(files, template, pattern):
    """Concrete instances for a dynamic route from its static-params generator.

    Only literals inside generateStaticParams/getStaticPaths/entries count (a `slug: 'x'` elsewhere in the
    file is not a page); `posts.map(p => ({slug: p.slug}))` reads the imported/declared array or JSON."""
    names = re.findall(r'\[(?:\.\.\.)?(\w+)\]|:(\w+)|\{(\w+)\}', pattern)
    names = [next(n for n in group if n) for group in names]
    if len(names) != 1:
        return []
    name = names[0]
    source = files.get(template, '')
    if not re.search(r'generateStaticParams|getStaticPaths|entries|staticPaths', source):
        return []
    aliases = None
    seen = []
    for body in _generator_bodies(source):
        values = re.findall(r'''\b''' + re.escape(name) + r'''\s*:\s*['"]([\w\-.~%]+)['"]''', body)
        for mapped in re.finditer(r'''(\w+)(?:\.\w+)*\s*\.\s*map\s*\(\s*(?:async\s*)?\(?\s*(\w+)\s*\)?\s*=>\s*\(?\s*\{[^}]*?\b''' + re.escape(name) +
                                  r'''\s*:\s*\2\.(\w+)''', body):
            if aliases is None:
                aliases = load_aliases(files)
            values += _array_field_values(files, template, mapped.group(1), mapped.group(3), aliases)
        for mapped in re.finditer(r'''(\w+)\s*\.\s*map\s*\(\s*\(?\s*\{\s*(\w+)\s*\}\s*\)?\s*=>\s*\(?\s*\{[^}]*?\b''' + re.escape(name) + r'''\b''', body):
            if aliases is None:
                aliases = load_aliases(files)
            values += _array_field_values(files, template, mapped.group(1), mapped.group(2), aliases)
        for value in values:
            if value not in seen:
                seen.append(value)
    return seen[:500]


def content_instances(files, pattern, template):
    """Instances for `/<prefix>/[slug]` from a matching content folder (md/mdx/json)."""
    match = re.fullmatch(r'(/[\w\-/]*?)/(?:\[(?:\.\.\.)?\w+\]|:\w+|\{\w+\})', pattern)
    if not match:
        return []
    prefix = match.group(1).strip('/')
    if not prefix:
        return []
    folders = [f'src/content/{prefix}/', f'content/{prefix}/', f'{prefix}/', f'_{prefix}/', f'src/{prefix}/', f'data/{prefix}/']
    instances = []
    for path in sorted(files):
        for folder in folders:
            if path.startswith(folder) and PurePosixPath(path).suffix in {'.md', '.mdx', '.markdown'} and path != template:
                stem = PurePosixPath(path).stem
                if stem in {'index', '_index', 'README'}:
                    continue
                slug = parse_front_matter(files[path]).get('slug') or re.sub(r'^\d{4}-\d{2}-\d{2}-', '', stem)
                instances.append((slug, path))
                break
    return instances[:500]
