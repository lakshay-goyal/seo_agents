"""BuildServeStage (graph node 'build_serve'): get a served copy of the site to measure, or record why there is none.

Order of preference: deployed site_url | pre-built HTML | install + build + preview | source-only.
"""

from __future__ import annotations

from seo_agents.shared.workflow_support.step_logger import progress


class BuildServeStage:
    """Stage B: a served site to measure (site_url | pre-built HTML | build+serve | source-only)."""

    name = 'build_serve'

    def __init__(self, site_server=None, page_renderer=None, url_manifest_builder=None):
        """site_server serves the site (default: SiteBuilderAndServer); page_renderer reports whether Playwright can
        render (default: PageRenderer); url_manifest_builder lists built-output URLs and the site's own hosts
        (default: UrlManifestBuilder). Defaults are created on use, keeping the graph import light."""
        self.site_server = site_server
        self.page_renderer = page_renderer
        self._url_manifest_builder = url_manifest_builder

    @property
    def url_manifest_builder(self):
        """The injected URL-manifest builder, else a new UrlManifestBuilder (imported on use: keeps the graph import light)."""
        if self._url_manifest_builder is not None:
            return self._url_manifest_builder
        from seo_agents.codebase_exploration.site_model.url_manifest import UrlManifestBuilder
        return UrlManifestBuilder()

    def __call__(self, state):
        config = state['config']
        if config['measure'] is False:
            return {'served': None, 'base_url': None, 'extra_urls': []}
        from seo_agents.codebase_exploration.live_site_measurement.site_build_and_serve.site_builder_and_server import SiteBuilderAndServer
        with progress('site graph: build/serve'):
            served = (self.site_server or SiteBuilderAndServer()).serve(config['root'], state['fingerprint'], site_url=config['site_url'], build=config['build'])
        config.setdefault('_served', []).append(served)  # closed by run_site_graph even if a later node fails
        if config['measure'] is None and served.mode == 'source-only':
            return {'served': None, 'base_url': None, 'extra_urls': [],
                    'limitations': state['limitations'] + ['Source-only: no site_url, no pre-built HTML and no build requested; '
                                                           'pass --site-url or --build for served/rendered measurements.']}
        extra = self.url_manifest_builder.build_output_urls(served.output_dir)
        if served.base_url:
            from seo_agents.codebase_exploration.live_site_measurement.live_site_probes import live_sitemap_urls
            extra += live_sitemap_urls(served.base_url,
                                       own_hosts=self.url_manifest_builder.site_hosts(state['snapshot'], config.get('site_url')))
        limitations = state['limitations'] + served.limitations
        if config['render'] and served.base_url:
            from seo_agents.codebase_exploration.live_site_measurement.page_renderer import PageRenderer
            if not (self.page_renderer or PageRenderer()).available():
                limitations.append('Rendering requested but Playwright is not installed; raw HTML lens only.')
        return {'served': served, 'base_url': served.base_url, 'extra_urls': extra, 'limitations': limitations}
