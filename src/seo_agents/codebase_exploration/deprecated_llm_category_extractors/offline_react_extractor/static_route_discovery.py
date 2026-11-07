"""Routes of a React / Next / static-HTML repository for the offline extractor (never executes code).

routes() prefers the evaluated React app (react_app_discovery.discover_app); otherwise it reads Next app/pages file
routes, static .html files and literal React Router `<Route path element={<X/>}>` bindings, falling back to the App
entry as '/'. source_files() is the deterministic repository scan it walks.
Part of the DEPRECATED opt-in path (offline mode='static' of deprecated_llm_category_extractors/).
"""

from pathlib import Path
import re

from seo_agents.codebase_exploration.deprecated_llm_category_extractors.offline_react_extractor.jsx_import_resolution import import_map
from seo_agents.codebase_exploration.source_code_analysis.repository_snapshot.snapshot_path_filters import SKIP_DIRS, TEXT_EXTS
from seo_agents.codebase_exploration.source_code_analysis.repository_snapshot.repository_path_resolution import path_relative_to_repo


def source_files(repo):
    """Deterministic scan with no silent file/page/match truncation."""
    import os
    for root, dirs, files in os.walk(repo, followlinks=False):
        dirs[:] = sorted(d for d in dirs if d not in SKIP_DIRS | {'seo_reports'} and not d.startswith('.'))
        for name in sorted(files):
            path = Path(root) / name
            if path.suffix.lower() in TEXT_EXTS and path.resolve().is_relative_to(repo):
                yield path


def routes(repo):
    """[{url, template, is_dynamic}] sorted by (url, template), de-duplicated."""
    from seo_agents.codebase_exploration.deprecated_llm_category_extractors.offline_react_extractor.react_source_evaluator.react_app_discovery import discover_app
    app = discover_app(repo)
    if app is not None:
        entry, urls, _ = app
        return [{'url': url, 'template': path_relative_to_repo(repo, entry), 'is_dynamic': False} for url in urls]
    found = []
    for path in source_files(repo):
        parts = list(path.relative_to(repo).parts)
        url = None
        if 'app' in parts and path.stem == 'page':
            segments = parts[parts.index('app') + 1:-1]
            url = '/' + '/'.join(s for s in segments if not s.startswith(('(', '@')))
        elif 'pages' in parts:
            segments = parts[parts.index('pages') + 1:]
            if segments[0] == 'api' or path.stem.startswith('_'):
                continue
            segments[-1] = path.stem
            if segments[-1] == 'index':
                segments.pop()
            url = '/' + '/'.join(segments)
        elif path.suffix in {'.html', '.htm'} and 'templates' not in parts:
            url = '/' + str(path.relative_to(repo).with_suffix(''))
            url = re.sub(r'/index$', '/', url)
        if url is not None:
            found.append({'url': url, 'template': path_relative_to_repo(repo, path), 'is_dynamic': '[' in url})
        # Literal React Router routes retain component bindings, not router source text.
        text = path.read_text(errors='replace')
        imports = import_map(repo, path, text)
        for match in re.finditer(r'<Route\b[^>]*\bpath=["\']([^"\']+)["\'][^>]*\belement=\{\s*<([\w]+)', text):
            target = imports.get(match[2])
            if target and match[1].startswith('/'):
                found.append({'url': match[1], 'template': path_relative_to_repo(repo, target), 'is_dynamic': ':' in match[1] or '*' in match[1]})
    if not found:
        for name in ('src/App.tsx', 'src/App.jsx', 'App.tsx', 'App.jsx'):
            entry = repo / name
            if entry.is_file():
                found.append({'url': '/', 'template': name, 'is_dynamic': False})
                break
    return sorted({(r['url'], r['template']): r for r in found}.values(), key=lambda r: (r['url'], r['template']))
