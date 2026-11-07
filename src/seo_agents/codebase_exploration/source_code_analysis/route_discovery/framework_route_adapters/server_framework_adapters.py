"""Route adapters for server frameworks: Django, Flask / FastAPI, Laravel, Rails, Express / Koa / Fastify, ASP.NET
Razor Pages (declared routes -> the view template each one renders)."""

from __future__ import annotations

import posixpath
import re

from seo_agents.codebase_exploration.source_code_analysis.route_discovery.framework_route_adapters.route_rows_and_file_routing import TEST_PATH, route_row_record
from seo_agents.codebase_exploration.source_code_analysis.route_discovery.framework_route_adapters.source_bracket_matching import index_after_matching_bracket


def find_template(files, name, directories):
    name = name.strip()
    for directory in directories:
        for candidate in (directory + name, directory + name + '.html'):
            if candidate in files:
                return candidate
    matches = [p for p in files if p.endswith('/' + name) or p == name]
    return matches[0] if len(matches) == 1 else None


def python_view_template(files, view_ref):
    """views.home -> render(request, 'home.html') -> templates/home.html."""
    module, _, function = view_ref.rpartition('.')
    candidates = [p for p in files if p.endswith('views.py') or p.endswith('/views/' + function + '.py')]
    if module:
        candidates.sort(key=lambda p: (module.split('.')[-1] not in p, p))
    for path in candidates:
        match = re.search(r'def\s+' + re.escape(function) + r'\s*\((.*?)(?=\ndef\s|\nclass\s|\Z)', files[path], re.S)
        if match:
            template = re.search(r'''(?:render|render_to_response|TemplateResponse)\s*\([^)]*?['"]([\w./\-]+\.html?)['"]''', match.group(0))
            if template:
                return find_template(files, template.group(1), ['templates/', posixpath.dirname(path) + '/templates/'])
    class_view = re.search(r'''template_name\s*=\s*['"]([^'"]+)['"]''', ''.join(files[p] for p in candidates))
    return None if not class_view else find_template(files, class_view.group(1), ['templates/'])


def django_routes(files):
    rows = []

    def walk(path, prefix, depth=0):
        if depth > 5 or path not in files:
            return
        for match in re.finditer(r'''\b(?:re_)?path\s*\(\s*r?['"]([^'"]*)['"]\s*,\s*([^,)]+)''', files[path]):
            pattern, target = match.group(1), match.group(2).strip()
            line = files[path].count('\n', 0, match.start()) + 1
            include = re.match(r'''include\s*\(\s*['"]([\w.]+)['"]''', target)
            if include:
                module = include.group(1).replace('.', '/') + '.py'
                walk(module if module in files else next((p for p in files if p.endswith(module)), ''), prefix + pattern, depth + 1)
                continue
            if target.startswith('TemplateView.as_view'):
                name = re.search(r'''template_name\s*=\s*['"]([^'"]+)''', target + files[path][match.end():match.end() + 200])
                template = find_template(files, name.group(1), ['templates/']) if name else None
            else:
                template = python_view_template(files, target.replace('.as_view()', ''))
            url = '/' + (prefix + pattern).lstrip('^').rstrip('$')
            rows.append(route_row_record(url, template or path, 'django-urls', line=line, declared_in=path, template_resolved=bool(template)))
    for path in sorted(p for p in files if p.endswith('urls.py')):
        if re.search(r'''\binclude\s*\(''', ''.join(files[q] for q in files if q.endswith('urls.py') and q != path)) and \
                any(path.replace('/', '.').removesuffix('.py').endswith(m) for m in re.findall(r'''include\s*\(\s*['"]([\w.]+)['"]''',
                    ''.join(files[q] for q in files if q.endswith('urls.py')))):
            continue  # included by another urls.py; walked from the root
        walk(path, '')
    return rows


def flask_routes(files):
    rows = []
    for path in sorted(p for p in files if p.endswith('.py') and not TEST_PATH.search(p)):
        for match in re.finditer(r'''@\w+\.(?:route|get)\s*\(\s*['"]([^'"]+)['"][^)]*\)\s*\n(?:@[^\n]+\n)*\s*(?:async\s+)?def\s+\w+\s*\([^)]*\)\s*(?:->[^:]+)?:(.*?)(?=\n@|\ndef\s|\nclass\s|\Z)''',
                                 files[path], re.S):
            template = re.search(r'''(?:render_template|TemplateResponse)\s*\(\s*['"]([^'"]+)['"]''', match.group(2))
            resolved = find_template(files, template.group(1), ['templates/', posixpath.dirname(path) + '/templates/']) if template else None
            if resolved:
                rows.append(route_row_record(match.group(1), resolved, 'flask-routes', line=files[path].count('\n', 0, match.start()) + 1, declared_in=path))
    return rows


def enclosing_prefix(ranges, offset):
    """Concatenated prefixes of every (start, end, prefix) range that contains offset, outermost first."""
    return ''.join(p.strip('/') + '/' for s, e, p in sorted(ranges) if s <= offset < e and p.strip('/'))


def laravel_routes(files):
    """routes/*.php (not api/console/channels): Route::get/view/any/match/resource(s), with
    Route::prefix('x')->group(...) and Route::group(['prefix' => 'x'], ...) prefixes applied."""
    rows = []
    for decl in sorted(p for p in files if re.match(r'^routes/[\w\-/]+\.php$', p)
                       and not re.search(r'(?:^|/)(?:api|console|channels)\.php$', p)):
        source = files[decl]
        ranges = []
        for group in re.finditer(r'''Route::(?:[\w:>\-()'"\s,]*?)prefix\s*\(\s*['"]([^'"]*)['"]\s*\)[^;{]*?->\s*group\s*\(''', source):
            paren = source.find('(', group.end() - 1)
            ranges.append((group.start(), index_after_matching_bracket(source, paren, '()'), group.group(1)))
        for group in re.finditer(r'''Route::group\s*\(\s*\[[^\]]*['"]prefix['"]\s*=>\s*['"]([^'"]*)['"]''', source):
            paren = source.find('(', group.start())
            ranges.append((group.start(), index_after_matching_bracket(source, paren, '()'), group.group(1)))
        for match in re.finditer(r'''Route::(get|view|any|match|resource|resources)\s*\(\s*(?:\[[^\]]*\]\s*,\s*)?['"]([^'"]+)['"]\s*,''', source):
            method, url = match.group(1), match.group(2)
            paren = source.find('(', match.start())
            body = source[match.end():index_after_matching_bracket(source, paren, '()') - 1]
            line = source.count('\n', 0, match.start()) + 1
            prefix = enclosing_prefix(ranges, match.start())
            full = '/' + prefix + url.strip('/')
            if method in {'resource', 'resources'}:
                name = url.strip('/').split('/')[-1].split('.')[-1]
                only = re.search(r'''->only\s*\(\s*\[([^\]]*)\]''', source[match.end():match.end() + 300])
                actions = set(re.findall(r'''['"](\w+)['"]''', only.group(1))) if only else {'index', 'show'}
                folder = name.replace('.', '/')
                param = '{' + (name[:-1] if name.endswith('s') else name) + '}'
                for action, path in (('index', full), ('show', full.rstrip('/') + '/' + param)):
                    if action in actions:
                        template = next((c for c in (f'resources/views/{folder}/{action}.blade.php', f'resources/views/{folder}/{action}.php') if c in files), None)
                        rows.append(route_row_record(path, template or decl, 'laravel-routes', line=line, declared_in=decl, template_resolved=bool(template)))
                continue
            view = re.search(r'''^\s*['"]([\w.\-/]+)['"]''', body) if method == 'view' else re.search(r'''\bview\s*\(\s*['"]([\w.\-/]+)['"]''', body)
            if not view:
                controller = re.search(r'''\[\s*([\w\\]+)::class\s*,\s*['"](\w+)['"]\s*\]|['"]([\w\\]+)@(\w+)['"]''', body)
                if controller:
                    cls = (controller.group(1) or controller.group(3)).split('\\')[-1]
                    action_name = controller.group(2) or controller.group(4)
                    file = next((p for p in files if p.endswith('/' + cls + '.php')), None)
                    if file:
                        view = re.search(r'function\s+' + re.escape(action_name) + r'\s*\(.*?\bview\s*\(\s*[\'"]([\w.\-/]+)[\'"]', files[file], re.S)
            if method in {'get', 'any', 'match'} and not view and re.search(r'\bresponse\(\)\s*->\s*json|\breturn\s+\[', body):
                continue  # JSON endpoint, not a page
            template = None
            if view:
                dotted = view.group(1).replace('.', '/')
                template = next((c for c in ('resources/views/' + dotted + '.blade.php', 'resources/views/' + dotted + '.php') if c in files), None)
            rows.append(route_row_record(full, template or decl, 'laravel-routes', line=line, declared_in=decl, template_resolved=bool(template)))
    return rows


def rails_routes(files):
    """config/routes.rb with namespace/scope/nested resources (structural parser in route_declaration_parsers/rails_route_dsl_parser.py)."""
    from seo_agents.codebase_exploration.source_code_analysis.route_discovery.route_declaration_parsers.rails_route_dsl_parser import rails_route_spans
    rows = []
    source = files.get('config/routes.rb', '')

    def view(controller, action):
        for ext in ('.html.erb', '.html.haml', '.html.slim', '.erb'):
            candidate = f'app/views/{controller}/{action}{ext}'
            if candidate in files:
                return candidate
        return None
    for start, end, url in rails_route_spans(source):
        code = re.sub(r'''(?:^|\s)#[^'"]*$''', '', source[start:end].strip()).strip()  # comment, not controller#action
        target = re.search(r'''(?:to:\s*|=>\s*)['"]([\w/]+)#(\w+)['"]|^root\s+['"]([\w/]+)#(\w+)['"]''', code)
        if target:
            controller, action = (target.group(1), target.group(2)) if target.group(1) else (target.group(3), target.group(4))
        elif re.match(r'resources?\s+:(\w+)', code):
            controller = re.match(r'resources?\s+:(\w+)', code).group(1)
            action = 'show' if url.endswith(':id') else 'index'
            namespace = [s for s in url.strip('/').split('/') if s and not s.startswith(':')][:-1]
            if namespace and view('/'.join(namespace + [controller]), action):
                controller = '/'.join(namespace + [controller])
        else:
            parts = [s for s in url.strip('/').split('/') if s and not s.startswith(':')]
            controller, action = ('/'.join(parts[:-1]), parts[-1]) if len(parts) > 1 else ('pages', parts[0] if parts else 'home')
        rows.append(route_row_record(url, view(controller, action) or 'config/routes.rb', 'rails-routes',
                        line=source.count('\n', 0, start) + 1, declared_in='config/routes.rb'))
    return rows


EXPRESS_ROUTE = re.compile(r'''\b(\w+)\.get\s*\(\s*['"`](/[^'"`]*)['"`]\s*,''')
HTML_RESPONSE = re.compile(r'''\bres\.render\s*\(\s*['"`]([^'"`]+)['"`]|\bres\.sendFile\s*\([^)]*?['"`]([^'"`]*\.html?)['"`]|'''
                           r'''\b(?:res|reply|ctx)\.(?:send|type\s*\(\s*['"]html['"]\s*\)\s*\.send|body\s*=)\s*\(?\s*[`'"]\s*<|'''
                           r'''\breply\.view\s*\(\s*['"`]([^'"`]+)['"`]|\bctx\.render\s*\(\s*['"`]([^'"`]+)['"`]''')


def express_routes(files):
    """Express/Koa/Fastify GET routes whose handler returns HTML (render, sendFile *.html, send `<...`),
    with `app.use('/prefix', router)` mount prefixes resolved across files."""
    rows = []
    sources = sorted(p for p in files if re.search(r'\.[cm]?[jt]s$', p) and not TEST_PATH.search(p) and 'node_modules' not in p)
    mounts = {}  # router file -> prefix
    for path in sources:
        source = files[path]
        imports = {}
        for match in re.finditer(r'''(?:const|let|var|import)\s+(\w+)\s*(?:=\s*require\s*\(\s*|from\s+)['"](\.[^'"]+)['"]''', source):
            imports[match.group(1)] = match.group(2)
        for match in re.finditer(r'''\b\w+\.use\s*\(\s*['"`](/[^'"`]*)['"`]\s*,\s*(?:require\s*\(\s*['"](\.[^'"]+)['"]\s*\)|(\w+))''', source):
            spec = match.group(2) or imports.get(match.group(3) or '')
            if spec:
                base = posixpath.normpath(posixpath.join(posixpath.dirname(path), spec))
                target = next((base + ext for ext in ('', '.js', '.ts', '.mjs', '.cjs', '/index.js', '/index.ts') if base + ext in files), None)
                if target:
                    mounts[target] = match.group(1).rstrip('/')
    for path in sources:
        source = files[path]
        for match in EXPRESS_ROUTE.finditer(source):
            if match.group(1) not in {'app', 'router', 'server', 'fastify', 'api', 'r', 'routes'} and not match.group(1).endswith(('Router', 'router', 'app', 'App')):
                continue
            paren = source.find('(', match.start())
            body = source[match.end():index_after_matching_bracket(source, paren, '()')]
            html = HTML_RESPONSE.search(body)
            if not html:
                continue
            name = next((g for g in (html.group(1), html.group(3), html.group(4)) if g), None)
            template = None
            if name:
                template = next((p for p in files if re.search(r'(?:^|/)views/' + re.escape(name.lstrip('/')) + r'(?:\.(?:ejs|pug|hbs|handlebars|njk|html|liquid|mustache))?$', p)), None)
            elif html.group(2):
                template = next((p for p in files if p.endswith(html.group(2).lstrip('./'))), None)
            url = mounts.get(path, '') + match.group(2)
            rows.append(route_row_record(url, template or path, 'express-routes', declared_in=path, line=source.count('\n', 0, match.start()) + 1))
    return rows


def razor_routes(files):
    rows = []
    for path in sorted(files):
        match = re.match(r'^(?:.*/)?Pages/(.+)\.cshtml$', path)
        if match and not re.search(r'(?:^|/)_|/Shared/', match.group(1)):
            directive = re.search(r'''@page\s+"([^"]+)"''', files[path])
            stem = re.sub(r'(?:^|/)Index$', '', match.group(1))
            rows.append(route_row_record(directive.group(1) if directive else '/' + stem.lower(), path, 'razor-pages'))
    return rows
