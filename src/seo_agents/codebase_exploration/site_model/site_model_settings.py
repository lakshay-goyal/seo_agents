"""Site-model settings: each option is the explicit argument, else its setting (utils/config.py; an environment
variable of the same name overrides it).

Settings: SEO_RENDER, SEO_BUILD, SEO_SITE_URL, SEO_MEASURE_PREBUILT, SEO_MAX_PAGES, SEO_MEASURE_WORKERS,
SEO_GAP_WORKERS (+ the OPENROUTER_API_KEY credential), SEO_LIGHTHOUSE, SEO_CHECK_LINKS.
"""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path

from seo_agents.shared.exploration_contract.exploration_signals import ExplorationSignals
from seo_agents.utils.config import setting_flag_where_empty_means_off, setting_int, setting_text
from seo_agents.utils.env_config import openrouter_api_key


def resolve_site_model_settings(repo_path=None, *, site_url=None, render=None, build=None, run_gap_workers=None,
                                output_dir=None, deterministic=None, measure=None, lighthouse=None, check_links=None,
                                max_pages=None, workers=None, timeout=30):
    """The config dict SiteModelWorkflow runs with (see explore_site for what each option means).

    `exploration_signals` holds the SEO signal collectors' results as a plain {collector name: result} dict (the
    config travels in the graph state, which a checkpointer serialises); the stages read it through
    ExplorationSignals."""
    render = setting_flag_where_empty_means_off('SEO_RENDER') if render is None else render
    build = setting_flag_where_empty_means_off('SEO_BUILD') if build is None else build
    site_url = site_url or setting_text('SEO_SITE_URL') or None
    config = {
        'root': Path(repo_path or Path.cwd()).resolve(), 'site_url': site_url, 'render': render, 'build': build,
        # None = auto: measure when asked to, else when pre-built static HTML exists (serving files runs no repo code).
        'measure': True if (site_url or render or build) and measure is None else
                   (None if setting_flag_where_empty_means_off('SEO_MEASURE_PREBUILT') else False) if measure is None
                   else measure,
        'max_pages': max_pages or setting_int('SEO_MAX_PAGES'),
        'workers': workers or setting_int('SEO_MEASURE_WORKERS'), 'workers_explicit': bool(workers),
        'timeout': timeout,
        'gap_workers': run_gap_workers if run_gap_workers is not None else (
            setting_flag_where_empty_means_off('SEO_GAP_WORKERS') and bool(openrouter_api_key())),
        'lighthouse': lighthouse if lighthouse is not None else setting_flag_where_empty_means_off('SEO_LIGHTHOUSE'),
        'check_links': check_links if check_links is not None else setting_flag_where_empty_means_off('SEO_CHECK_LINKS'),
        'output_dir': output_dir, 'begun': datetime.now(timezone.utc),
        'exploration_signals': (deterministic.results_by_collector_name if isinstance(deterministic, ExplorationSignals)
                                else deterministic),
    }
    return config
