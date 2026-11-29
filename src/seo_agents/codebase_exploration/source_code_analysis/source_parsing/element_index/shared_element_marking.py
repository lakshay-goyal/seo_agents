"""Mark the elements of layout shells, and of files composed into more than one file, as `shared` (with `used_by`)."""

from __future__ import annotations

from collections import defaultdict
import re


SHELL_LAYOUT_OR_PARTIAL_FILE = re.compile(r'(?:^|/)(?:app\.html|_document\.[jt]sx?|_app\.[jt]sx?|app\.vue|root\.[jt]sx|theme\.liquid|header\.php|footer\.php|'
                                          r'baseof\.html|base\.html|application\.html\.erb|default\.(?:html|vue|astro|njk|hbs|liquid))$|'
                                          r'(?:^|/)(?:_layouts|layouts?)/|(?:^|/)app/layout\.[jt]sx?$|(?:^|/)routes/\+layout\.svelte$|(?:^|/)(?:_includes|partials|parts|template-parts)/(?:header|footer|nav)')
SPA_SHELL = re.compile(r'''id=["'](?:root|app|__next|___gatsby|svelte)["']|<app-root\b|<script[^>]+type=["']module["']''')


def mark_shared(elements, refs, files):
    """`shared` + `used_by` on elements of shells/layouts and of files composed into more than one file."""
    importers = defaultdict(set)
    for ref in refs:
        if ref.get('resolved') and ref['resolved'] != ref['file']:
            importers[ref['resolved']].add(ref['file'])
    for element in elements:
        if element.get('component_ref') and element['component_ref'] != element['file']:
            importers[element['component_ref']].add(element['file'])
    shells = {path for path in files if SHELL_LAYOUT_OR_PARTIAL_FILE.search(path)
              or (path.endswith('index.html') and path.count('/') <= 1 and SPA_SHELL.search(files[path] or ''))}
    shared = {}
    for path in {e['file'] for e in elements}:
        users = importers.get(path, set())
        if path in shells or len(users) > 1 or users & shells:
            shared[path] = sorted(users)[:10] or ['*']
    for element in elements:
        if element['file'] in shared:
            element['shared'], element['used_by'] = True, shared[element['file']]
    return shells
