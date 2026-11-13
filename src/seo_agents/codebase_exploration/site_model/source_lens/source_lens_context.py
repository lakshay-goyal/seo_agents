"""Hold the per-repository lookups shared by every page (element maps, i18n, named routes, site config) and page compositions."""

from __future__ import annotations

from collections import defaultdict
import re
from pathlib import PurePosixPath

from seo_agents.codebase_exploration.source_code_analysis.source_parsing.element_index.page_composition import composition_edges, layout_chain, page_composition


class SourceLensContext:
    """Per-repository lookups shared by every page."""

    def __init__(self, snapshot, index, fingerprint):
        self.files = snapshot['files']
        self.assets = snapshot.get('assets', {})
        self.index = index
        self.fingerprint = fingerprint
        self.by_file = defaultdict(list)
        for element in index['elements']:
            self.by_file[element['file']].append(element)
        self.children = defaultdict(list)
        self.by_id = {}
        for element in index['elements']:
            self.by_id[element['id']] = element
            if element.get('parent'):
                self.children[element['parent']].append(element)
        self.usages = defaultdict(list)  # component file -> usage elements
        for element in index['elements']:
            if element.get('component_ref'):
                self.usages[element['component_ref']].append(element)
        self.default_locale = self._default_locale()
        self.named_routes = self._named_routes()
        self.site_config = self._site_config()
        self.imports = defaultdict(dict)
        for ref in index['refs']:
            if ref['kind'] == 'import':
                for name in re.findall(r'[A-Za-z_$][\w$]*', ref.get('names', '')):
                    self.imports[ref['file']][name] = ref.get('resolved') or ref['spec']
        self._meta_cache = {}
        self._compositions = {}
        self.composition_edges = composition_edges(index)   # shared by every page's composition walk
        self.page_templates = set()
        self.shells = set(index.get('shells') or [])
        self.entry_components = {}
        self.file_pages = {}
        from seo_agents.codebase_exploration.site_model.url_manifest import site_hosts
        self.own_hosts = site_hosts(snapshot)

    def composition(self, page):
        key = (page.get('id'), page.get('template'))
        if key not in self._compositions:
            self._compositions[key] = composition_for(self, page)
        return self._compositions[key]

    def _default_locale(self):
        locales = [entry.get('locale') for entries in self.index['i18n'].values() for entry in entries if entry.get('locale')]
        if any('default' in entry['file'] for entries in self.index['i18n'].values() for entry in entries):
            default = next(entry['locale'] for entries in self.index['i18n'].values() for entry in entries if 'default' in entry['file'])
            return default
        return 'en' if 'en' in locales else (locales[0] if locales else None)

    def i18n(self, key):
        entries = self.index['i18n'].get(key) or []
        if not entries:
            return None
        preferred = [e for e in entries if 'default' in e['file']] or [e for e in entries if e.get('locale') == self.default_locale] or entries
        return preferred[0]

    def _named_routes(self):
        routes = {}
        for path, text in self.files.items():
            if path.endswith('urls.py'):
                for match in re.finditer(r'''path\s*\(\s*r?['"]([^'"]*)['"][^)]*?name\s*=\s*['"]([\w\-]+)['"]''', text):
                    routes[match.group(2)] = '/' + match.group(1)
            elif path.endswith('web.php'):
                for match in re.finditer(r'''Route::\w+\s*\(\s*['"]([^'"]+)['"].*?->name\s*\(\s*['"]([\w.\-]+)['"]''', text):
                    routes[match.group(2)] = match.group(1)
            elif path.endswith('.py'):
                for match in re.finditer(r'''@\w+\.(?:route|get)\s*\(\s*['"]([^'"]+)['"][^)]*\)\s*\n(?:@[^\n]+\n)*\s*def\s+(\w+)''', text):
                    routes[match.group(2)] = match.group(1)
        return routes

    def _site_config(self):
        config = {}
        for name in ('config.toml', 'hugo.toml', 'config.yaml', 'hugo.yaml', '_config.yml', '_config.yaml', 'config.yml'):
            text = self.files.get(name)
            if not text:
                continue
            for number, line in enumerate(text.splitlines(), 1):
                match = re.match(r'''^\s*(title|description|baseURL|baseurl|url|languageCode)\s*[=:]\s*["']?([^"'\n#]+?)["']?\s*$''', line)
                if match and match.group(1).lower() not in config:
                    config[match.group(1).lower()] = {'value': match.group(2).strip(), 'file': name, 'line': number}
        return config


def hugo_layouts(page, files):
    template = page['template']
    if not template.startswith('content/'):
        return []
    section = template.split('/')[1] if template.count('/') > 1 else ''
    is_list = PurePosixPath(template).stem == '_index'
    chain = ['layouts/_default/baseof.html']
    if page['url'] == '/' and 'layouts/index.html' in files:
        chain.append('layouts/index.html')
    else:
        kind = 'list' if is_list else 'single'
        chain.append(next((c for c in (f'layouts/{section}/{kind}.html', f'layouts/_default/{kind}.html') if c in files), f'layouts/_default/{kind}.html'))
    return [c for c in chain if c in files]


def composition_for(ctx, page):
    template = page['template']
    layouts = list(layout_chain(template, ctx.files, ctx.fingerprint))
    if ctx.fingerprint.get('primary') == 'hugo':
        layouts = hugo_layouts(page, ctx.files) + layouts
    others = ctx.page_templates - {template}
    page_files = set(page_composition(ctx.index, template, exclude=others, edges=ctx.composition_edges))
    composition = page_composition(ctx.index, template, layouts=layouts, exclude=others, edges=ctx.composition_edges)
    # Inheritance parents found through refs (extends/front-matter layout) are shared shells.
    shells = {ref['resolved'] for ref in ctx.index['refs'] if ref['file'] in page_files and ref.get('resolved')
              and ref['kind'] in {'template-include', 'front-matter-layout', 'blade-include', 'hbs-layout', 'liquid-layout', 'razor-layout', 'wp-part'}
              and re.search(r'extends|layout|header|footer|base', ref['kind'] + ' ' + (ref['spec'] or '') + ' ' + ref['resolved'])}
    page_files -= shells
    return composition, page_files
