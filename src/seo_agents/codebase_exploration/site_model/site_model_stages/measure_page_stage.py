"""MeasurePageStage (graph node 'measure_page', one Send per URL): raw + rendered lenses and the page's internal links."""

from __future__ import annotations

import re
from urllib.parse import urlsplit

from seo_agents.codebase_exploration.site_model.site_model_stages.crawl_url_selection import fetch_url


class MeasurePageStage:
    """Stage D (one per URL, via Send): raw + rendered lenses and the internal links found on the page."""

    name = 'measure_page'

    def __init__(self, page_renderer=None):
        """page_renderer fetches and renders one URL (default: a PageRenderer, created on first use because importing
        live_site_measurement/page_renderer.py registers the browser-pool exit hook)."""
        self.page_renderer = page_renderer

    def __call__(self, item):
        from seo_agents.codebase_exploration.live_site_measurement.page_renderer import PageRenderer
        from seo_agents.codebase_exploration.site_model.site_model_assembly.lighthouse_and_link_checks import same_site
        from seo_agents.codebase_exploration.site_model.site_model_assembly.page_assembly import best_summary
        from seo_agents.codebase_exploration.site_model.url_manifest import normalize_path
        base = item['base_url']
        result = (self.page_renderer or PageRenderer()).measure(item['url'], render=item['render'], timeout=item['timeout'])
        found = []
        raw = (result.get('lenses') or {}).get('raw') or {}
        if raw.get('status') not in {'success', None}:
            return {'measured': {item['path']: result}, 'depth': {item['path']: item['level']} if item['level'] is not None else {}, 'found': []}
        own = set(item.get('own_hosts') or [])
        for link in (best_summary(result) or {}).get('links', []):
            resolved = link.get('resolved')
            if not resolved:
                continue
            local = same_site(resolved, base)
            host = (urlsplit(resolved).hostname or '').lower()
            if not local and host not in own:
                continue
            target = normalize_path(resolved, base, own_hosts=own)
            if target and not re.search(r'\.(?:pdf|png|jpe?g|gif|svg|webp|avif|ico|zip|xml|txt|json|css|js|mjs|md|mdx|csv|mp4|mp3|woff2?)$', target, re.I):
                # Fetch exactly what the page linked to (keeps .html / trailing slash / base path) on the measured host.
                fetch = resolved if local else fetch_url(base, urlsplit(resolved).path or '/')
                found.append((target, item['path'], fetch.split('#', 1)[0]))
        depth = {item['path']: item['level']} if item['level'] is not None else {}
        return {'measured': {item['path']: result}, 'depth': depth, 'found': found}
