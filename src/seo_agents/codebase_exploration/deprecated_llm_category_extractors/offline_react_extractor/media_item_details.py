"""media_details(): one media item enriched with its local asset file, probed bytes / dimensions and loading behaviour.

Part of the DEPRECATED opt-in path (offline mode='static' of deprecated_llm_category_extractors/).
"""

from pathlib import Path
from urllib.parse import unquote, urlsplit

from seo_agents.codebase_exploration.source_code_analysis.repository_snapshot.repository_path_resolution import path_relative_to_repo


def media_details(repo, item):
    """The item plus asset_file, format, size / intrinsic and declared dimensions, effective loading and a size review."""
    item = dict(item)
    src = item.get('src')
    path = None
    if src and not urlsplit(src).scheme and not src.startswith('//'):
        clean = unquote(urlsplit(src).path)
        candidates = [repo / 'public' / clean.lstrip('/'), (repo / item['file']).parent / clean, repo / clean.lstrip('/')]
        path = next((p for p in candidates if p.is_file() and p.resolve().is_relative_to(repo)), None)
    from seo_agents.codebase_exploration.source_code_analysis.page_content.asset_probe import probe_asset
    measurements = probe_asset(path) if path else {}
    size = measurements.get('size_bytes')
    width = measurements.get('intrinsic_width')
    height = measurements.get('intrinsic_height')
    loading = item.get('loading')
    unknown_loading = bool({'loading', 'priority', 'preload'} & set(item.get('unresolved_attributes', [])))
    if not loading and not unknown_loading and item['kind'] in {'img', 'next-image', 'iframe'}:
        loading = 'eager' if item.get('priority') == 'true' or item.get('preload') == 'true' or item['kind'] != 'next-image' else 'lazy'
    return {**item, 'src': src, 'format': Path(urlsplit(src).path).suffix.lstrip('.').lower() if src else None, 'asset_file': path_relative_to_repo(repo, path) if path else None,
            'size_bytes': size, 'intrinsic_width': width, 'intrinsic_height': height,
            'duration_seconds': measurements.get('duration_seconds'), 'probe_status': measurements.get('measurement_status', 'unresolved-or-remote'),
            'declared_width': item.get('width'), 'declared_height': item.get('height'),
            'effective_loading': loading, 'loading_basis': 'unknown-dynamic' if unknown_loading else 'declared' if 'loading' in item else 'framework-or-browser-default' if loading else 'not-applicable',
            'measurement_status': 'local-source-file' if path else 'unresolved-or-remote',
            'size_review': 'not-an-image-budget' if item['kind'] not in {'img', 'next-image'} else 'over_200_kib_review' if size is not None and size > 200 * 1024 else 'within_200_kib_budget' if size is not None else 'unknown',
            'size_budget_note': 'Review budget only; source bytes are not optimized transfer bytes. Display size and placement are needed to assess undersizing.'}
