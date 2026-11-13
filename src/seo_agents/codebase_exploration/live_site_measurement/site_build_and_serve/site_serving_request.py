"""SiteServingRequest: one build_and_serve call's inputs, its shared log, and the output directories to try.

The candidate output directories and the SEO_MEASURE_PREBUILT mode are computed once, the first time a serving
strategy asks for them (always in that order: directories first, then the mode).
"""

from __future__ import annotations

import functools
from pathlib import Path

from seo_agents.codebase_exploration.live_site_measurement.site_build_and_serve.built_html_root_detection import spa_rewrite_configured
from seo_agents.utils.config import setting_text

STATIC_DIRS = ('out', 'dist', 'build', '_site', 'public', '.output/public', 'docs', 'site', 'www', '.vitepress/dist',
               'build/client', '.svelte-kit/output/prerendered/pages', 'storybook-static')


class SiteServingRequest:
    """Inputs of one build_and_serve call plus the log and limitations every serving strategy appends to."""

    def __init__(self, repo_path, fingerprint, *, site_url=None, build=None, timeout=900):
        self.root = Path(repo_path).resolve()
        self.build = setting_text('SEO_BUILD') == '1' if build is None else build
        self.log, self.limitations = [], []
        self.fingerprint, self.site_url, self.timeout = fingerprint, site_url, timeout

    @functools.cached_property
    def output_directories(self):
        """(package_dir, spa, candidates): where the build output may live, declared output dirs first."""
        root, fingerprint = self.root, self.fingerprint
        package_dir = root / Path(fingerprint.get('package_json') or 'package.json').parent
        spa = fingerprint.get('renderer') == 'csr' or spa_rewrite_configured(root)
        declared = [package_dir / d for d in fingerprint.get('build', {}).get('output_dirs', [])]
        # public/ and static/ hold *source* assets for most bundlers; only trust them when the framework builds into them.
        generic = [package_dir / d for d in STATIC_DIRS if d not in {'public', 'static', 'site', 'www', 'docs'} or
                   (fingerprint.get('renderer') == 'static' and not fingerprint.get('package_json'))]
        candidates = declared + [d for d in generic if d not in declared]
        if fingerprint.get('primary') in {'static-html', 'unknown'} or fingerprint.get('family') == 'html':
            candidates.insert(0, root)
        return package_dir, spa, candidates

    @functools.cached_property
    def prebuilt(self):
        """SEO_MEASURE_PREBUILT: '0' forbids serving committed output, '1' prefers it, else 'auto'."""
        return prebuilt_mode()


def prebuilt_mode():
    """Committed build output (dist/, out/) may be stale; serve it only when no build runs, unless
    SEO_MEASURE_PREBUILT=0 forbids it or SEO_MEASURE_PREBUILT=1 prefers it over building."""
    return setting_text('SEO_MEASURE_PREBUILT').lower()
