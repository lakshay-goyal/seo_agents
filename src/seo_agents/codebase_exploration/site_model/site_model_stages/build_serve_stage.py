"""BuildServeStage (graph node 'build_serve'): get a served copy of the site to measure, or record why there is none.

Order of preference: deployed site_url | pre-built HTML | install + build + preview | source-only.
The tools are imported on use, which keeps importing the graph light.
"""

from __future__ import annotations

from seo_agents.shared.workflow_support.step_logger import progress


class BuildServeStage:
    """Stage B: a served site to measure (site_url | pre-built HTML | build+serve | source-only).

    Tools: SiteBuilderAndServer, UrlManifestBuilder (built-output URLs, the site's own hosts), PageRenderer."""

    def __init__(self, served_sites):
        """served_sites: the run's list of served sites; each one this stage serves is appended, and the workflow
        closes them all when the run ends."""
        self.served_sites = served_sites

    def __call__(self, state):
        config = state['config']
        if config['measure'] is False:
            return {'served': None, 'base_url': None, 'extra_urls': []}
        from seo_agents.codebase_exploration.live_site_measurement.site_build_and_serve.site_builder_and_server import SiteBuilderAndServer
        from seo_agents.codebase_exploration.site_model.url_manifest import UrlManifestBuilder
        with progress('site graph: build/serve'):
            served = SiteBuilderAndServer().serve(config['root'], state['fingerprint'], site_url=config['site_url'], build=config['build'])
        self.served_sites.append(served)
        if config['measure'] is None and served.mode == 'source-only':
            return {'served': None, 'base_url': None, 'extra_urls': [],
                    'limitations': state['limitations'] + ['Source-only: no site_url, no pre-built HTML and no build requested; '
                                                           'pass --site-url or --build for served/rendered measurements.']}
        url_manifest_builder = UrlManifestBuilder()
        extra = url_manifest_builder.build_output_urls(served.output_dir)
        if served.base_url:
            from seo_agents.codebase_exploration.live_site_measurement.live_site_probes import live_sitemap_urls
            extra += live_sitemap_urls(served.base_url,
                                       own_hosts=url_manifest_builder.site_hosts(state['snapshot'], config.get('site_url')))
        limitations = state['limitations'] + served.limitations
        if config['render'] and served.base_url:
            from seo_agents.codebase_exploration.live_site_measurement.page_renderer import PageRenderer
            if not PageRenderer().available():
                limitations.append('Rendering requested but Playwright is not installed; raw HTML lens only.')
        return {'served': served, 'base_url': served.base_url, 'extra_urls': extra, 'limitations': limitations}
