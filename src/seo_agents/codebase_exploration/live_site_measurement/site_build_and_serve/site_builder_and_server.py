"""Stage B entry: SiteBuilderAndServer gets a served copy of the target site (best effort, time-boxed) to measure.

Order of preference:
1. `site_url` given              -> measure the deployed site (no build);
2. static HTML already on disk   -> serve it (plain HTML repos, committed `docs/`, `out/`);
3. build enabled (SEO_BUILD=1)   -> install + build with the detected package manager or
                                    generator (npm/pnpm/yarn/bun, hugo, jekyll, eleventy),
                                    then serve the output dir, or start the preview server;
4. otherwise                     -> source-only mode, with the reason recorded.

Server-rendered stacks that need their own runtime (WordPress/PHP, Shopify, Django,
Rails, Laravel, .NET, Ghost) are measured only through `site_url`; their source is
still fully analysed by the source lens.

Building runs repository code. It is meant for the sandbox container only and is opt-in.
Safety: install/build/preview get an allowlisted environment (`safe_env`: no tokens or API keys),
run in their own process group (killed as a group on timeout) and, when the driver runs as root,
as the unprivileged SEO_BUILD_USER. Readiness means a 2xx/3xx answer, not "any HTTP answer".
Package managers follow `packageManager`/lockfiles (yarn berry `--immutable`, monorepo installs at
the workspace root); preview servers get per-tool port flags (`next start -p`, `vite preview --port`).
Committed build output is served only when no build runs (SEO_MEASURE_PREBUILT=0 forbids it,
=1 prefers it) and is flagged as possibly stale. SEO_INSTRUMENT=1 stamps data-seo-src source
locations on Vite apps through a temporary wrapper config (best effort; client files untouched).
"""

from __future__ import annotations

from seo_agents.codebase_exploration.live_site_measurement.site_build_and_serve.dependency_installation import install_dependencies
from seo_agents.codebase_exploration.live_site_measurement.site_build_and_serve.site_serving_request import SiteServingRequest
from seo_agents.codebase_exploration.live_site_measurement.site_build_and_serve.site_serving_strategy_factory import SiteServingStrategyFactory


def build_and_serve(repo_path, fingerprint, *, site_url=None, build=None, timeout=900, strategy_factory=None):
    """Try each serving strategy in preference order; the first ServedSite wins (the last one always answers).

    strategy_factory (default SiteServingStrategyFactory()) creates the strategies in preference order."""
    request = SiteServingRequest(repo_path, fingerprint, site_url=site_url, build=build, timeout=timeout)
    for strategy in (strategy_factory or SiteServingStrategyFactory()).create_all_in_order():
        served = strategy.try_serve(request)
        if served is not None:
            return served
    return None


class SiteBuilderAndServer:
    """Tool: get a served site to measure: site_url | pre-built HTML | install + build + serve | source-only."""

    name = 'site_builder_and_server'

    def __init__(self, strategy_factory=None):
        """strategy_factory: creates the serving strategies in preference order (default SiteServingStrategyFactory())."""
        self.strategy_factory = strategy_factory or SiteServingStrategyFactory()

    def serve(self, repo_path, fingerprint, *, site_url=None, build=None, timeout=900):
        """The ServedSite to measure (see build_and_serve), using the injected strategy factory."""
        return build_and_serve(repo_path, fingerprint, site_url=site_url, build=build, timeout=timeout,
                               strategy_factory=self.strategy_factory)

    def install(self, repo_path, fingerprint, *, timeout=900):
        """(ok, log, limitations): install the repository's dependencies once; a later serve() reuses them."""
        log, limitations = [], []
        ok = install_dependencies(repo_path, fingerprint, log, limitations, timeout=timeout)
        return ok, log, limitations
