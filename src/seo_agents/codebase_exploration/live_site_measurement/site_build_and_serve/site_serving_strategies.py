"""The ways to get a served site, one strategy class each, tried in order by SiteServingStrategyFactory.

    DeployedSiteUrlStrategy           1. site_url given -> measure the deployed site (no build)
    ServerRuntimeSourceOnlyStrategy      server-rendered stack without a build command -> source-only
    PrebuiltStaticFilesStrategy       2. static HTML already on disk -> serve it (flagged possibly stale)
    BuildDisabledSourceOnlyStrategy      building disabled -> source-only, with the reason
    InstallBuildAndPreviewStrategy    3. install + build, then serve the output dir or start the preview server

Every strategy has try_serve(request) -> ServedSite, or None to let the next strategy try.
"""

from __future__ import annotations

from seo_agents.codebase_exploration.live_site_measurement.site_build_and_serve.credential_free_environment import build_identity
from seo_agents.codebase_exploration.live_site_measurement.site_build_and_serve.dependency_installation import install_dependencies, install_plan
from seo_agents.codebase_exploration.live_site_measurement.site_build_and_serve.preview_server import start_preview
from seo_agents.codebase_exploration.live_site_measurement.site_build_and_serve.repository_process_runner import run_in_process_group
from seo_agents.codebase_exploration.live_site_measurement.site_build_and_serve.served_site import ServedSite
from seo_agents.codebase_exploration.live_site_measurement.site_build_and_serve.source_location_instrumentation import instrument_enabled, instrumented_build
from seo_agents.codebase_exploration.live_site_measurement.site_build_and_serve.built_html_root_detection import html_root
from seo_agents.codebase_exploration.live_site_measurement.site_build_and_serve.static_site_file_server import serve_directory


class DeployedSiteUrlStrategy:
    """site_url given: measure the deployed site; nothing is installed, built or served locally."""

    def try_serve(self, request):
        site_url = request.site_url
        if site_url:
            return ServedSite('site_url', site_url.rstrip('/'), log=['measuring user-supplied site_url'])
        return None


class ServerRuntimeSourceOnlyStrategy:
    """WordPress/PHP, Django, Rails, ... with no build command need their own runtime: only site_url measures them."""

    def try_serve(self, request):
        fingerprint, log, limitations = request.fingerprint, request.log, request.limitations
        if fingerprint.get('needs_runtime') and not fingerprint.get('build', {}).get('command'):
            limitations.append(f"{fingerprint['primary']} renders on a {fingerprint['needs_runtime']} runtime; pass site_url to measure served pages.")
            return ServedSite('source-only', log=log, limitations=limitations)
        return None


class PrebuiltStaticFilesStrategy:
    """Serve static HTML already on disk when no build runs (or SEO_MEASURE_PREBUILT=1 prefers it; =0 forbids it)."""

    def try_serve(self, request):
        root, fingerprint, build, log, limitations = request.root, request.fingerprint, request.build, request.log, request.limitations
        package_dir, spa, candidates = request.output_directories
        prebuilt = request.prebuilt
        if not build or prebuilt == '1':
            if prebuilt != '0':
                served = serve_existing(candidates, root, fingerprint, spa, log, limitations)
                if served:
                    return served
        return None


class BuildDisabledSourceOnlyStrategy:
    """Building is disabled and nothing pre-built was served: source-only mode, with the reason recorded."""

    def try_serve(self, request):
        build, log, limitations, prebuilt = request.build, request.log, request.limitations, request.prebuilt
        if not build:
            limitations.append('No pre-built static HTML found and building is disabled (SEO_BUILD=1 / build=True); source-only mode.'
                               if prebuilt != '0' else 'SEO_MEASURE_PREBUILT=0 and building is disabled; source-only mode.')
            return ServedSite('source-only', log=log, limitations=limitations)
        return None


class InstallBuildAndPreviewStrategy:
    """Install + build with the detected package manager, then serve the output dir or start the preview server."""

    def try_serve(self, request):
        root, fingerprint, timeout, log, limitations = request.root, request.fingerprint, request.timeout, request.log, request.limitations
        package_dir, spa, candidates = request.output_directories
        detected = fingerprint.get('package_manager')
        manager = install_plan(root, fingerprint)['manager']
        identity = build_identity()
        if not install_dependencies(root, fingerprint, log, limitations, timeout=timeout):
            return ServedSite('source-only', log=log, limitations=limitations)
        command = list((fingerprint.get('build') or {}).get('command') or []) or None
        if command and detected and manager and command[0] == detected:
            command[0] = manager
        cleanup = lambda: None  # noqa: E731
        if instrument_enabled() and fingerprint.get('package_json'):
            instrumented, cleanup = instrumented_build(package_dir, fingerprint, log, limitations)
            command = instrumented or command
        try:
            built = not command or run_in_process_group(command, package_dir, timeout, log, env={'NODE_ENV': 'production'})
        finally:
            cleanup()
        if not built:
            limitations.append('Build failed; source-only mode. See build log.')
            return ServedSite('source-only', log=log, limitations=limitations)
        for directory in candidates:
            served_root = html_root(directory) if directory.is_dir() else None
            if served_root and served_root != root:
                server, base = serve_directory(served_root, spa=spa)
                log.append('serving build output ' + str(served_root.relative_to(root)) + (' (SPA fallback)' if spa else ''))
                return ServedSite('static-dir', base, output_dir=served_root, log=log, limitations=limitations, server=server)
        preview = (fingerprint.get('build') or {}).get('preview_script')
        if preview and manager:
            served = start_preview(manager, preview, package_dir, fingerprint, identity, log, limitations)
            if served is not None:
                return served
        else:
            limitations.append('Build produced no static HTML and no preview script exists; source-only mode.')
        return ServedSite('source-only', log=log, limitations=limitations)


def serve_existing(candidates, root, fingerprint, spa, log, limitations):
    for directory in candidates:
        served_root = html_root(directory) if directory.is_dir() else None
        if served_root and not (fingerprint.get('package_json') and directory == root and fingerprint.get('renderer') != 'static'):
            server, base = serve_directory(served_root, spa=spa)
            where = str(served_root.relative_to(root)) if served_root != root else '.'
            log.append('serving existing static HTML from ' + where + (' (SPA fallback to index.html)' if spa else ''))
            if fingerprint.get('package_json') and served_root != root:
                limitations.append(f'Measured committed build output `{where}/` without rebuilding; it may be stale '
                                   'relative to the source (pass --build for a fresh build).')
            return ServedSite('static-dir', base, output_dir=served_root, log=log, limitations=limitations, server=server)
    return None
