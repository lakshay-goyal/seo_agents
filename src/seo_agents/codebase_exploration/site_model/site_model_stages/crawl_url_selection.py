"""Crawl URL selection shared by the stages: which URL to fetch for a page, and which crawled URLs answered.

    fetch_url()   the URL to request for a page (url_manifest and measure_page stages)
    ok_paths()    crawled URLs that answered successfully (attribute and assemble stages)
"""

from __future__ import annotations

from urllib.parse import urljoin


def ok_paths(measured):
    """Crawled URLs that answered successfully; failures stay findings, not pages."""
    good = []
    for path, result in measured.items():
        raw = (result.get('lenses') or {}).get('raw') or {}
        if raw.get('status') == 'success' or (raw.get('status') in {None, 'failed', 'timeout'} and
                                              any((result['lenses'].get(d) or {}).get('status') == 'success' for d in ('desktop', 'mobile'))):
            good.append(path)
    return good


def fetch_url(base, path, fetch_path=None):
    """URL to request for a page: the original file path when known (e.g. /about.html), never the
    normalised key; a base URL with a path prefix (GitHub Pages) is not duplicated."""
    target = fetch_path or path
    if target.startswith(('http://', 'https://')):
        return target
    return urljoin(base.rstrip('/') + '/', target.lstrip('/'))
