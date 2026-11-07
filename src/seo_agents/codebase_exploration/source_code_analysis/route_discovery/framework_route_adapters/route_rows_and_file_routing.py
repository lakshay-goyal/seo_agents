"""Shared building blocks of every route adapter: the URL row shape, placeholder syntax, and the generic file-system router.

A row is {url, template, kind, is_dynamic, adapter, params?, line?, ...}. Patterns keep the framework's own
placeholder syntax (`[slug]`, `:slug`, `{post}`, `<slug:slug>`).
"""

from __future__ import annotations

import posixpath
import re
from pathlib import PurePosixPath


DYNAMIC = re.compile(r'\[[^\]]+\]|(?:^|/):\w+|\{[^}]+\}|<[^>]+>|\*')
# One route placeholder in any framework syntax: [[...x]], [...x], [x], :x(?), {x}, <x> / <conv:x>, *
ROUTE_PARAMETER_PLACEHOLDER = re.compile(r'\[\[?\.\.\.[^\]/]+\]?\]|\[[^\]/]+\]|:[A-Za-z_]\w*\??|\{[^}/]+\}|<(?:[^:>/]+:)?[^>/]+>|\*')
INTERCEPTING = re.compile(r'^\((?:\.{1,3}|\.\.\)\(\.\.)\)')  # Next intercepting routes: (.)x (..)x (..)(..)x (...)x
I18N_PARAMS = {'locale', 'lang', 'lng', 'language', 'hl'}
TEST_PATH = re.compile(r'(?:^|/)(?:tests?|__tests__|fixtures|spec|e2e|cypress|playwright|stories|node_modules)/|\.(?:test|spec|stories)\.')


def substitute(pattern, value):
    """Fill the first placeholder of a route pattern with `value`."""
    return ROUTE_PARAMETER_PLACEHOLDER.sub(lambda _: str(value), pattern, count=1)


def route_row_record(url, template, adapter, kind='page', **extra):
    """One URL row {url, template, kind, adapter, is_dynamic, **extra}: url normalised to one leading slash, no
    trailing or doubled slashes; is_dynamic when the url still has a placeholder."""
    url = '/' + url.strip('/') if url not in ('', '/') else '/'
    url = re.sub(r'/{2,}', '/', url)
    return {'url': url, 'template': template, 'kind': kind, 'adapter': adapter,
            'is_dynamic': bool(DYNAMIC.search(url)), **extra}


def strip_segments(parts, *, groups=True, private=True):
    kept = []
    for part in parts:
        if INTERCEPTING.match(part):
            return None  # intercepting route: renders an existing URL in a modal, not a URL of its own
        if groups and re.fullmatch(r'\([^()]*\)', part):
            continue
        if part.startswith('@'):
            return None  # parallel-route slot: not a URL of its own
        if private and part.startswith('_'):
            return None
        kept.append(part)
    return kept


def file_routes(files, base, suffixes, adapter, *, index_names=('index',), skip=(), page_file=None, kind='page'):
    """Generic file-system router: base/**/name.ext -> /path."""
    rows = []
    for path in sorted(files):
        if not path.startswith(base) or TEST_PATH.search(path):
            continue
        relative = path[len(base):]
        suffix = PurePosixPath(relative).suffix
        if suffix not in suffixes:
            continue
        stem = relative[:-len(suffix)]
        parts = stem.split('/')
        if page_file:
            if parts[-1] != page_file:
                continue
            parts = parts[:-1]
        elif parts[-1] in index_names:
            parts = parts[:-1]
        if any(re.fullmatch(pattern, '/'.join(parts) or '/') for pattern in skip):
            continue
        parts = strip_segments(parts)
        if parts is None:
            continue
        rows.append(route_row_record('/'.join(parts), path, adapter, kind))
    return rows


def framework_marker_root_directories(files, marker):
    """Directories that contain a framework marker (monorepo-aware)."""
    found = sorted({posixpath.dirname(p) for p in files if re.search(marker, p) and 'node_modules' not in p})
    return [d + '/' if d else '' for d in found] or ['']
