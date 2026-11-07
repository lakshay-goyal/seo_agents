"""Route adapters for static site generators and plain static sites: Gatsby, Docusaurus / VitePress docs, Jekyll, Hugo,
Eleventy, and static HTML files (content + front-matter permalinks, redirects and aliases)."""

from __future__ import annotations

import posixpath
import re
from pathlib import PurePosixPath

from seo_agents.codebase_exploration.source_code_analysis.route_discovery.framework_route_adapters.route_rows_and_file_routing import TEST_PATH, file_routes, route_row_record
from seo_agents.codebase_exploration.source_code_analysis.route_discovery.framework_route_adapters.page_front_matter import as_string_list, parse_front_matter, has_front_matter
from seo_agents.codebase_exploration.source_code_analysis.route_discovery.framework_route_adapters.source_bracket_matching import index_after_matching_bracket, blank_nested_bracket_contents


GATSBY_COMPONENT_VAR = re.compile(
    r'''(?:const|let|var)\s+(\w+)\s*=\s*(?:path\.resolve\s*\(|require\.resolve\s*\()?\s*[`'"]([^`'"]+\.(?:js|jsx|ts|tsx))[`'"]''')
GATSBY_COMPONENT = re.compile(
    r'''\bcomponent\s*:\s*(?:path\.resolve\s*\(|require\.resolve\s*\()?\s*(?:[`'"]([^`'"]+)[`'"]|(\w+))''')


def gatsby_routes(files):
    rows = file_routes(files, 'src/pages/', {'.js', '.jsx', '.tsx', '.ts'}, 'gatsby-pages', skip=(r'404',))
    for path in ('gatsby-node.js', 'gatsby-node.ts', 'gatsby-node.mjs'):
        source = files.get(path, '')
        variables = {m.group(1): m.group(2) for m in GATSBY_COMPONENT_VAR.finditer(source)}
        for call in re.finditer(r'\bcreatePage\s*\(\s*\{', source):
            brace = call.end() - 1
            body = blank_nested_bracket_contents(source[brace:index_after_matching_bracket(source, brace)])  # nested context:{...} no longer ends the object
            url = re.search(r'''\bpath\s*:\s*([`'"])(.+?)\1''', body)
            if not url:
                continue
            component = GATSBY_COMPONENT.search(body)
            target = (component.group(1) or variables.get(component.group(2) or '')) if component else None
            if target:
                target = re.sub(r'^\$\{__dirname\}/', '', target)
                target = posixpath.normpath(target[2:] if target.startswith('./') else target)
            pattern = re.sub(r'\$\{[^}]+\}', ':param', url.group(2))
            rows.append(route_row_record(pattern, target if target in files else path, 'gatsby-create-page',
                            line=source.count('\n', 0, call.start()) + 1, declared_in=path))
    return rows


def docs_routes(files, base='docs/', adapter='docs'):
    return file_routes(files, base, {'.md', '.mdx'}, adapter, index_names=('index', 'README', 'readme'))


DOC_FILE = re.compile(r'(?:^|/)(?:README|CHANGELOG|CONTRIBUTING|CODE_OF_CONDUCT|LICEN[CS]E|SECURITY|HISTORY)(?:\.[\w.]+)?$', re.I)


def _redirect_sources(fields, *keys):
    """Hugo `aliases`, Jekyll `redirect_from`, Eleventy `redirect_from`: URLs that should redirect here."""
    return [v if v.startswith('/') else '/' + v for key in keys for v in as_string_list(fields.get(key)) if v]


def jekyll_routes(files):
    rows = []
    config = files.get('_config.yml', '') or files.get('_config.yaml', '')
    permalink = re.search(r'(?m)^permalink:\s*(\S+)', config)
    for path in sorted(files):
        if path.startswith(('_', '.', 'vendor/', 'node_modules/')) or TEST_PATH.search(path):
            continue
        if PurePosixPath(path).suffix not in {'.md', '.markdown', '.html'}:
            continue
        source = files[path]
        if not has_front_matter(source):
            continue  # Jekyll only renders files with front matter
        fields = parse_front_matter(source)
        if str(fields.get('published', '')).lower() == 'false':
            continue
        url = fields.get('permalink') or '/' + re.sub(r'(?:^|/)index$', '', path.rsplit('.', 1)[0])
        rows.append(route_row_record(str(url), path, 'jekyll-pages', layout=fields.get('layout'),
                        redirect_from=_redirect_sources(fields, 'redirect_from') or None))
    for path in sorted(p for p in files if p.startswith('_posts/')):
        match = re.match(r'_posts/(?:.+/)?(\d{4})-(\d{2})-(\d{2})-(.+)\.(?:md|markdown|html)$', path)
        if match:
            fields = parse_front_matter(files[path])
            if str(fields.get('published', '')).lower() == 'false':
                continue
            style = (permalink.group(1) if permalink else '/:categories/:year/:month/:day/:title:output_ext')
            title = fields.get('slug') or match.group(4)
            url = fields.get('permalink') or (style.replace(':categories/', '').replace(':year', match.group(1))
                                              .replace(':month', match.group(2)).replace(':day', match.group(3))
                                              .replace(':title', str(title)).replace(':output_ext', '.html'))
            if url in {'pretty', 'date'}:
                url = f'/{match.group(1)}/{match.group(2)}/{match.group(3)}/{title}/'
            rows.append(route_row_record(str(url), path, 'jekyll-posts', kind='content-page', layout=fields.get('layout'),
                            redirect_from=_redirect_sources(fields, 'redirect_from') or None))
    return rows


def hugo_content_dir(files):
    for name in ('hugo.toml', 'config.toml', 'hugo.yaml', 'config.yaml', 'hugo.yml', 'config.yml',
                 'config/_default/hugo.toml', 'config/_default/config.toml'):
        match = re.search(r'''(?im)^\s*contentDir\s*[=:]\s*["']?([\w./\-]+)''', files.get(name, ''))
        if match:
            return match.group(1).strip('/') + '/'
    return 'content/'


def hugo_routes(files):
    rows = []
    base = hugo_content_dir(files)
    for path in sorted(files):
        if not path.startswith(base):
            continue
        match = re.match(r'^(.+)\.(?:md|markdown|html|adoc|org)$', path[len(base):])
        if not match:
            continue
        fields = parse_front_matter(files[path])
        if str(fields.get('draft', '')).lower() == 'true' or str(fields.get('headless', '')).lower() == 'true':
            continue
        relative = match.group(1)
        language = None
        lang = re.match(r'^(.+)\.([a-z]{2}(?:-[a-z]{2})?)$', relative)  # index.fr.md -> fr translation
        if lang:
            relative, language = lang.group(1), lang.group(2)
        if fields.get('url'):
            url = str(fields['url'])
        else:
            parts = relative.split('/')
            if parts[-1] in {'_index', 'index'}:
                parts = parts[:-1]
            elif fields.get('slug'):
                parts[-1] = str(fields['slug'])
            url = '/'.join(parts)
            if language:
                url = language + '/' + url
        rows.append(route_row_record(url, path, 'hugo-content', kind='content-page',
                        section_list=PurePosixPath(relative).name == '_index',
                        aliases=_redirect_sources(fields, 'aliases') or None, language=language))
    if not any(r['url'] == '/' for r in rows) and 'layouts/index.html' in files:
        rows.append(route_row_record('/', 'layouts/index.html', 'hugo-home'))
    return [{k: v for k, v in r.items() if v is not None} for r in rows]


def eleventy_routes(files):
    rows = []
    config = next((files[p] for p in files if re.search(r'(?:^|/)(?:\.eleventy|eleventy\.config)\.[cm]?js$', p)), '')
    input_dir = re.search(r'''input\s*:\s*['"]([^'"]+)['"]''', config)
    base = (input_dir.group(1).strip('./') + '/') if input_dir and input_dir.group(1).strip('./') else ''
    for path in sorted(files):
        if not path.startswith(base) or '/_' in '/' + path[len(base):] or TEST_PATH.search(path):
            continue
        if path.startswith(('node_modules/', 'vendor/')) or (DOC_FILE.search(path) and not has_front_matter(files[path])):
            continue
        name = PurePosixPath(path).name
        if not (name.endswith('.11ty.js') or PurePosixPath(path).suffix in {'.md', '.njk', '.liquid', '.html', '.hbs', '.pug', '.webc'}):
            continue
        fields = parse_front_matter(files[path])
        relative = path[len(base):].removesuffix('.11ty.js').rsplit('.', 1)[0] if not name.endswith('.11ty.js') \
            else path[len(base):].removesuffix('.11ty.js')
        url = fields.get('permalink') or '/' + re.sub(r'(?:^|/)index$', '', relative)
        if isinstance(url, list) or str(url).lower() == 'false':
            continue
        url = str(url)
        templated = bool(re.search(r'\{\{|\{%', url))
        if templated:
            url = re.sub(r'\{\{[^}]*\}\}|\{%[^%]*%\}', ':param', url)
        rows.append(route_row_record(url, path, 'eleventy', layout=fields.get('layout'), **({'pagination': True} if fields.get('pagination') or templated else {})))
    return rows


def static_routes(files):
    rows = []
    for path in sorted(files):
        if PurePosixPath(path).suffix.lower() not in {'.html', '.htm'} or TEST_PATH.search(path):
            continue
        if re.search(r'(?:^|/)(?:_|partials?/|includes?/|components?/|layouts?/|templates?/|node_modules/|vendor/)', path):
            continue
        if re.search(r'(?:^|/)(?:README|LICENSE)', path):
            continue
        stem = path.rsplit('.', 1)[0]
        stem = re.sub(r'^(?:public|static|src|site|www|docs)/', '', stem)
        kind = 'not-found' if PurePosixPath(stem).name in {'404', '500'} else 'page'
        rows.append(route_row_record(re.sub(r'(?:^|/)index$', '', stem), path, 'static-html', kind=kind))
    return rows
