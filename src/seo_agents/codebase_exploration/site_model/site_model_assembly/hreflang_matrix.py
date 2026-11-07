"""hreflang reciprocity matrix: every hreflang target must link back, and each annotated page needs x-default."""

from __future__ import annotations

from seo_agents.codebase_exploration.site_model.url_manifest import normalize_path


def hreflang_matrix(pages):
    """Reciprocity: every hreflang target must link back; x-default presence."""
    by_url = {}
    for page in pages:
        for entry in page['head'].get('hreflang') or []:
            by_url.setdefault(page['url'], []).append(entry)
    issues = []
    for url, entries in by_url.items():
        for entry in entries:
            target = normalize_path(entry.get('href')) if entry.get('href') else None
            if target is None or target == url:
                continue
            back = by_url.get(target)
            if back is None:
                issues.append({'page': url, 'target': entry.get('href'), 'issue': 'target page has no hreflang annotations (or is not in the model)'})
            elif not any(normalize_path(e.get('href') or '') == url for e in back):
                issues.append({'page': url, 'target': entry.get('href'), 'issue': 'no return link'})
        if not any((e.get('hreflang') or '').lower() == 'x-default' for e in entries):
            issues.append({'page': url, 'issue': 'no x-default'})
    return {'pages_with_hreflang': len(by_url), 'issues': issues[:200]}
