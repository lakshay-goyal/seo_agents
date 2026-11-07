"""asset_manifest(): every media file in the repository with its page references (unused media kept distinct).

Part of the DEPRECATED opt-in path (offline mode='static' of deprecated_llm_category_extractors/).
"""

from pathlib import Path

from seo_agents.codebase_exploration.source_code_analysis.repository_snapshot.snapshot_path_filters import SKIP_DIRS
from seo_agents.codebase_exploration.source_code_analysis.repository_snapshot.repository_path_resolution import path_relative_to_repo


def asset_manifest(repo, pages):
    """Keep unused media distinct from page-visible or interaction-only media."""
    import os
    from seo_agents.codebase_exploration.source_code_analysis.page_content.asset_probe import probe_asset
    usages = {}
    for page in pages:
        for item in page['items']:
            if item.get('asset_file'):
                usages.setdefault(item['asset_file'], []).append({'url': page['url'], 'source_id': item['source_id'], 'ui_state': item.get('ui_state', 'initial')})
    assets = []
    extensions = {'.png', '.jpg', '.jpeg', '.gif', '.webp', '.avif', '.svg', '.mp4', '.webm', '.mov', '.mp3', '.wav', '.ogg'}
    for root, dirs, files in os.walk(repo, followlinks=False):
        dirs[:] = sorted(d for d in dirs if d not in SKIP_DIRS | {'seo_reports'} and not d.startswith('.'))
        for name in sorted(files):
            path = Path(root) / name
            if path.suffix.lower() not in extensions or not path.resolve().is_relative_to(repo):
                continue
            filename = path_relative_to_repo(repo, path)
            references = usages.get(filename, [])
            assets.append({'asset_file': filename, 'format': path.suffix.lower().lstrip('.'), **probe_asset(path), 'page_references': references, 'usage_status': 'page-referenced' if references else 'not-in-page-media-inventory'})
    return assets
