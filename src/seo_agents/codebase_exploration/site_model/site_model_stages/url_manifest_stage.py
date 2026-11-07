"""UrlManifestStage (graph node 'url_manifest'): the URL manifest of the site and the first crawl frontier."""

from __future__ import annotations

from seo_agents.codebase_exploration.site_model.site_model_stages.crawl_url_selection import fetch_url
from seo_agents.shared.workflow_support.step_logger import log


class UrlManifestStage:
    """Stage C: URL manifest and the first crawl frontier."""

    name = 'url_manifest'

    def __init__(self, url_manifest_builder=None):
        """url_manifest_builder builds the URL manifest (default: UrlManifestBuilder, created on each use)."""
        self._url_manifest_builder = url_manifest_builder

    @property
    def url_manifest_builder(self):
        """The injected URL-manifest builder, else a new UrlManifestBuilder (imported on use: keeps the graph import light)."""
        if self._url_manifest_builder is not None:
            return self._url_manifest_builder
        from seo_agents.codebase_exploration.site_model.url_manifest import UrlManifestBuilder
        return UrlManifestBuilder()

    def __call__(self, state):
        manifest = self.url_manifest_builder
        hosts = manifest.site_hosts(state['snapshot'], state['config'].get('site_url'))
        pages, notes = manifest.build(state['snapshot'], state['fingerprint'], routes=state.get('routes'),
                                      site_url=state.get('base_url'), extra_urls=state.get('extra_urls', []),
                                      learned_rows=state.get('learned', []), own_hosts=hosts)
        frontier = []
        base = state.get('base_url')
        if base:
            frontier = [('/', 0, fetch_url(base, '/', None))] + [
                (p['url'], None, fetch_url(base, p['url'], p.get('fetch_path')))
                for p in pages if p['instance_status'] in {'static', 'concrete'} and p['url'] != '/']
        log(f"url manifest: {len(pages)} URLs ({notes.get('adapter')}); measuring {len(frontier)}")
        return {'pages': pages, 'manifest_notes': notes, 'frontier': frontier[:state['config']['max_pages']],
                'own_hosts': sorted(hosts), 'wave': 0}
