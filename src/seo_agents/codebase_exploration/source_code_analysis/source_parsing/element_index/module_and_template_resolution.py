"""Resolve composition edges to captured files: JS/TS module specifiers (tsconfig/Vite aliases) and template references.

Also links component elements to the file that defines them and adds the section refs of Shopify JSON templates.
"""

from __future__ import annotations

from collections import defaultdict
import json
import posixpath
import re
from pathlib import PurePosixPath

from seo_agents.codebase_exploration.source_code_analysis.source_parsing.element_index.data_file_indexer import first_line


def load_aliases(files):
    """Module aliases from tsconfig/jsconfig paths, Vite/webpack aliases and framework defaults."""
    aliases = []
    for path in sorted(files):
        name = PurePosixPath(path).name
        if name in {'tsconfig.json', 'jsconfig.json'} or re.fullmatch(r'tsconfig\.[\w.]+\.json', name):
            text = re.sub(r'(?<![:"\w])//[^\n]*|/\*.*?\*/', '', files[path], flags=re.S)
            text = re.sub(r',(\s*[}\]])', r'\1', text)
            try:
                options = json.loads(text).get('compilerOptions') or {}
            except (ValueError, AttributeError):
                continue
            base = posixpath.normpath(posixpath.join(posixpath.dirname(path), options.get('baseUrl') or '.'))
            for key, targets in (options.get('paths') or {}).items():
                for target in targets[:2] if isinstance(targets, list) else []:
                    aliases.append((key.rstrip('*'), posixpath.normpath(posixpath.join(base, target.rstrip('*'))).rstrip('/') + '/'
                                    if target.endswith('*') or target.endswith('/') else posixpath.normpath(posixpath.join(base, target)), path))
            if options.get('baseUrl'):
                aliases.append(('', base.rstrip('/') + '/' if base != '.' else '', path))
        elif re.fullmatch(r'(?:vite|vitest|webpack|nuxt|astro|svelte|quasar)\.config\.[cm]?[jt]s|vue\.config\.js', name):
            for match in re.finditer(r'''['"]?(@[\w/\-]*|~[\w/\-]*|\$[\w/\-]+)['"]?\s*:\s*(?:path\.)?(?:resolve|join|fileURLToPath)?\(?[^'"\n]*['"]\.?/?([\w./\-]+)['"]''', files[path]):
                root = posixpath.dirname(path)
                aliases.append((match.group(1).rstrip('/') + '/', posixpath.normpath(posixpath.join(root, match.group(2))) + '/', path))
    defaults = [('@/', 'src/'), ('~/', 'src/'), ('@/', ''), ('~/', ''), ('$lib/', 'src/lib/'), ('@components/', 'src/components/'),
                ('~~/', ''), ('@@/', ''), ('#/', 'src/'), ('src/', 'src/')]
    aliases.extend((prefix, target, 'framework-default') for prefix, target in defaults)
    return aliases


SCRIPT_EXTS = ('.tsx', '.ts', '.jsx', '.js', '.mjs', '.vue', '.svelte', '.astro', '.mdx', '.json')


def resolve_module(file, spec, files, aliases):
    if not spec:
        return None
    candidates = []
    if spec.startswith('.'):
        candidates.append(posixpath.normpath(posixpath.join(posixpath.dirname(file), spec)))
    elif spec.startswith('/'):
        candidates.append(spec.lstrip('/'))
    else:
        for prefix, target, _ in aliases:
            if prefix and spec.startswith(prefix):
                candidates.append(posixpath.normpath(target + spec[len(prefix):]))
            elif prefix and spec == prefix.rstrip('/'):
                candidates.append(target.rstrip('/'))
            elif not prefix and target is not None:
                candidates.append(posixpath.normpath(posixpath.join(target, spec)))
    for base in candidates:
        for candidate in [base] + [base + ext for ext in SCRIPT_EXTS] + [base + '/index' + ext for ext in SCRIPT_EXTS]:
            if candidate in files:
                return candidate
    return None


def _wp_part_candidates(file, ref, spec, root):
    part = ref.get('fn', 'header')
    return [root + part + ('-' + spec if spec else '') + '.php', root + part + '.php',
            root + 'parts/' + part + '.html', root + 'block-template-parts/' + part + '.html']


def _wp_template_part_candidates(file, ref, spec, root):
    name = ref.get('name')
    return ([root + spec + '-' + name + '.php'] if name else []) + [root + spec + '.php']


def _blade_include_candidates(file, ref, spec, root):
    dotted = spec.replace('.', '/')
    return ['resources/views/' + dotted + '.blade.php', 'resources/views/' + dotted + '/index.blade.php']


def _blade_component_candidates(file, ref, spec, root):
    dotted = spec.replace('.', '/').replace('::', '/')
    return ['resources/views/components/' + dotted + '.blade.php', 'resources/views/components/' + dotted + '/index.blade.php']


def _rails_partial_candidates(file, ref, spec, root):
    directory, _, name = spec.rpartition('/')
    base = 'app/views/' + (directory + '/' if directory else posixpath.relpath(posixpath.dirname(file), 'app/views') + '/')
    return [base + '_' + name + ext for ext in ('.html.erb', '.erb', '.html.haml', '.html.slim')]


def _front_matter_layout_candidates(file, ref, spec, root):
    return [root + '_layouts/' + spec + ext for ext in ('.html', '.liquid', '.njk', '.md')] + \
           ['_layouts/' + spec + '.html', '_includes/layouts/' + spec + '.njk', '_includes/' + spec + '.njk',
            '_includes/' + spec, 'src/_includes/' + spec, 'src/_includes/layouts/' + spec + '.njk', 'src/layouts/' + spec + '.astro']


def _razor_candidates(file, ref, spec, root):
    return ['Views/Shared/' + spec + '.cshtml', 'Pages/Shared/' + spec + '.cshtml', spec.lstrip('~/')]


# Candidate file paths per template reference kind, tried in order: the one place to add a template language
# (Open/Closed). Each entry takes (referencing file, ref, spec, theme root) and returns candidate paths.
TEMPLATE_CANDIDATES_BY_REF_KIND = {
    'liquid-snippet': lambda file, ref, spec, root: [root + 'snippets/' + spec + '.liquid', root + '_includes/' + spec,
                                                     root + '_includes/' + spec + '.liquid'],
    'liquid-section': lambda file, ref, spec, root: [root + 'sections/' + spec + '.liquid'],
    'liquid-section-group': lambda file, ref, spec, root: [root + 'sections/' + spec + '.json'],
    'liquid-layout': lambda file, ref, spec, root: [root + 'layout/' + spec + '.liquid'],
    'jekyll-include': lambda file, ref, spec, root: [root + '_includes/' + spec, '_includes/' + spec],
    'front-matter-layout': _front_matter_layout_candidates,
    'wp-part': _wp_part_candidates,
    'wp-template-part': _wp_template_part_candidates,
    'wp-block-part': lambda file, ref, spec, root: [root + 'parts/' + spec + '.html', root + 'block-template-parts/' + spec + '.html'],
    'wp-pattern': lambda file, ref, spec, root: [root + 'patterns/' + spec.split('/')[-1] + '.php'],
    'php-include': lambda file, ref, spec, root: [posixpath.normpath(posixpath.join(posixpath.dirname(file), spec)),
                                                  root + spec.lstrip('/')],
    'blade-include': _blade_include_candidates,
    'blade-component': _blade_component_candidates,
    'rails-partial': _rails_partial_candidates,
    'ejs-include': lambda file, ref, spec, root: [posixpath.normpath(posixpath.join(posixpath.dirname(file), spec)) + ext
                                                  for ext in ('', '.ejs')] + ['views/' + spec + '.ejs'],
    'hbs-partial': lambda file, ref, spec, root: [root + 'partials/' + spec + '.hbs', 'views/partials/' + spec + '.hbs',
                                                  root + spec + '.hbs'],
    'hbs-layout': lambda file, ref, spec, root: [root + spec + '.hbs', root + 'layouts/' + spec + '.hbs'],
    'hugo-partial': lambda file, ref, spec, root: [root + 'layouts/partials/' + spec, root + 'layouts/partials/' + spec + '.html',
                                                   'layouts/partials/' + spec, 'layouts/_partials/' + spec],
    'razor-partial': _razor_candidates,
    'razor-layout': _razor_candidates,
    'template-include': lambda file, ref, spec, root: [posixpath.normpath(posixpath.join(posixpath.dirname(file), spec))],
}


def resolve_template(file, ref, files, by_name):
    """Resolve a template-language reference to a captured file (best effort, unique matches only)."""
    spec, kind = ref['spec'], ref['kind']
    root = theme_root(file)
    candidate_paths = TEMPLATE_CANDIDATES_BY_REF_KIND.get(kind)
    candidates = candidate_paths(file, ref, spec, root) if candidate_paths else []
    for candidate in candidates:
        if candidate in files:
            return candidate
    # Template directories differ per project (Django app/templates/, Twig templates/, Nunjucks _includes/):
    # accept a unique suffix match.
    tail = spec.lstrip('./')
    if kind in {'template-include', 'jekyll-include', 'php-include', 'ejs-include', 'hbs-partial', 'hugo-partial', 'front-matter-layout'} and tail:
        matches = [p for p in by_name.get(PurePosixPath(tail).name, []) if p.endswith(tail) or p.endswith(tail + '.html')
                   or p.endswith(tail + '.njk') or p.endswith(tail + '.hbs')]
        if len(matches) == 1:
            return matches[0]
    return None


def theme_root(file):
    """Directory that holds a theme's conventional folders (Shopify/WordPress/Hugo/Jekyll/Ghost)."""
    parts = PurePosixPath(file).parts
    markers = {'layout', 'sections', 'snippets', 'templates', 'layouts', 'parts', 'patterns', '_includes', '_layouts',
               'partials', 'blocks', 'config', 'locales', 'assets', 'template-parts', 'inc'}
    for index, part in enumerate(parts[:-1]):
        if part in markers:
            return '/'.join(parts[:index]) + '/' if index else ''
    return posixpath.dirname(file) + '/' if posixpath.dirname(file) else ''


def resolve_refs(refs, files, aliases, by_name):
    """Resolve each import to a captured module and each template reference to a captured file."""
    for ref in refs:
        if ref['kind'] in {'import', 'dynamic-import'}:
            ref['resolved'] = resolve_module(ref['file'], ref['spec'], files, aliases)
            ref['external'] = ref['resolved'] is None and not ref['spec'].startswith(('.', '/'))
        else:
            ref['resolved'] = resolve_template(ref['file'], ref, files, by_name)


def link_components(elements, refs, files, by_name):
    """Point component elements at the file that defines them (import name -> resolved file)."""
    imported = defaultdict(dict)
    for ref in refs:
        if ref['kind'] == 'import' and ref.get('resolved'):
            for name in re.findall(r'[A-Za-z_$][\w$]*', ref.get('names', '')):
                imported[ref['file']][name] = ref['resolved']
    local_components = defaultdict(set)  # file -> function components defined in it
    for element in elements:
        if element.get('component_fn'):
            local_components[element['file']].add(element['component_fn'])
    for element in elements:
        if element['kind'] == 'component':
            head = element['tag'].split('.')[0]
            target = imported[element['file']].get(head)
            if target is None and head in local_components.get(element['file'], ()):
                target = element['file']  # same-file component (`function Section({title})` used as <Section title=...>)
                element['component_fn_ref'] = head
            if target is None and element['tag'].startswith('x-'):
                target = resolve_template(element['file'], {'spec': element['tag'][2:], 'kind': 'blade-component'}, files, by_name)
            if target is None and element['lang'] in {'vue', 'html'}:
                pascal = ''.join(part.capitalize() for part in re.split(r'[-_]', element['tag']))
                target = next((p for p in by_name.get(pascal + '.vue', []) + by_name.get(element['tag'] + '.vue', [])), None)
            if target:
                element['component_ref'] = target


def shopify_sections(files, refs):
    """Shopify JSON templates/section groups reference sections by `type`."""
    for file in sorted(files):
        if not re.search(r'(?:^|/)(?:templates(?:/customers)?|sections)/[^/]+\.json$', file):
            continue
        try:
            document = json.loads(re.sub(r'^\s*/\*.*?\*/', '', files[file], flags=re.S))
        except ValueError:
            continue
        sections = document.get('sections') if isinstance(document, dict) else None
        if not isinstance(sections, dict):
            continue
        order = document.get('order') if isinstance(document.get('order'), list) else list(sections)
        root = theme_root(file)
        for key in order:
            section = sections.get(key)
            if not isinstance(section, dict) or not isinstance(section.get('type'), str):
                continue
            target = root + 'sections/' + section['type'] + '.liquid'
            refs.append({'file': file, 'line': first_line(files[file], key), 'kind': 'shopify-json-section', 'spec': section['type'],
                         'resolved': target if target in files else None, 'section_key': key})
