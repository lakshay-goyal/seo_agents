"""Site-model settings: each option is the explicit argument, else its environment variable, else the default.

Environment variables: SEO_RENDER, SEO_BUILD, SEO_SITE_URL, SEO_MEASURE_PREBUILT, SEO_MAX_PAGES, SEO_MEASURE_WORKERS,
SEO_GAP_WORKERS (+ OPENROUTER_API_KEY), SEO_LIGHTHOUSE, SEO_CHECK_LINKS.
"""

from __future__ import annotations

from datetime import datetime, timezone
import os
from pathlib import Path

from seo_agents.shared.config.environment_settings import lenient_env_flag
from seo_agents.shared.exploration_contract.exploration_signals import ExplorationSignals


def resolve_site_model_settings(repo_path=None, *, site_url=None, render=None, build=None, run_gap_workers=None,
                                output_dir=None, deterministic=None, measure=None, lighthouse=None, check_links=None,
                                max_pages=None, workers=None, timeout=30):
    """The config dict SiteModelWorkflow runs with (see explore_site for what each option means).

    `exploration_signals` holds the SEO signal collectors' results as a plain {collector name: result} dict (the
    config travels in the graph state, which a checkpointer serialises); the stages read it through
    ExplorationSignals."""
    render = lenient_env_flag('SEO_RENDER') if render is None else render
    build = lenient_env_flag('SEO_BUILD') if build is None else build
    site_url = site_url or os.getenv('SEO_SITE_URL') or None
    config = {
        'root': Path(repo_path or Path.cwd()).resolve(), 'site_url': site_url, 'render': render, 'build': build,
        # None = auto: measure when asked to, else when pre-built static HTML exists (serving files runs no repo code).
        'measure': True if (site_url or render or build) and measure is None else
                   (None if lenient_env_flag('SEO_MEASURE_PREBUILT', True) else False) if measure is None else measure,
        'max_pages': max_pages or int(os.getenv('SEO_MAX_PAGES', '200')),
        'workers': workers or int(os.getenv('SEO_MEASURE_WORKERS', '4')), 'workers_explicit': bool(workers), 'timeout': timeout,
        'gap_workers': run_gap_workers if run_gap_workers is not None else (
            lenient_env_flag('SEO_GAP_WORKERS', True) and bool(os.getenv('OPENROUTER_API_KEY'))),
        'lighthouse': lighthouse if lighthouse is not None else lenient_env_flag('SEO_LIGHTHOUSE', True),
        'check_links': check_links if check_links is not None else lenient_env_flag('SEO_CHECK_LINKS', True),
        'output_dir': output_dir, 'begun': datetime.now(timezone.utc),
        'exploration_signals': (deterministic.results_by_collector_name if isinstance(deterministic, ExplorationSignals)
                                else deterministic),
    }
    return config
