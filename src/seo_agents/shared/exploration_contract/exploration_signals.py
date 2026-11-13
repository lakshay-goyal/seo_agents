"""EXPLORATION SIGNALS: what the SEO signal collectors found, as the site model receives it and as later stages read it.

The 17 SEO signal collectors run before the site model (codebase_exploration_workflow.py). Each stores one result dict
under its `name`, a data key that never changes (ADR 0004 section 6):

    {collector name: {'found_signals': [signal id], 'gaps': [{'id', 'label', ...}], 'signals': {...}, ...}}

That mapping travels in two forms, each read through one class here:

    ExplorationSignals   the full results of one run, handed to the site model (explore_site(..., deterministic=)):
                         routes() (the route collector's result: the routes the site model starts from),
                         deployment_config(), same_as_urls(), large_assets(), and site_summary() (written to site.json)
    SiteSignalSummary    site.json `deterministic_signals`: per summarised collector its found signal ids, gap ids
                         and the result keys in SITE_SUMMARY_KEPT_RESULT_KEYS. Read by the exploration shard writer,
                         the issue ranking, the report reader (ctx['site_gaps'] of every page) and off-page.

    gap_codes(), reported_gap_codes()   one collector's gap codes from ctx['site_gaps'] ({collector name: [gap code]})

Collector names read outside the collectors themselves are the *_COLLECTOR constants below; nothing else spells them.
"""

from __future__ import annotations

# ---------------------------------------------------------------- collector names (the `name` of each collector class)
ROUTES_COLLECTOR = 'routes'
CODE_EXPLORATION_COLLECTOR = 'code_exploration'
SITEMAP_ROBOTS_COLLECTOR = 'sitemap_robots'
CANONICALS_REDIRECTS_COLLECTOR = 'canonicals_redirects'
HTTPS_SECURITY_HEADERS_COLLECTOR = 'https_security_headers'
STRUCTURED_DATA_COLLECTOR = 'structured_data'
HREFLANG_I18N_COLLECTOR = 'hreflang_i18n'
PERFORMANCE_WEB_VITALS_COLLECTOR = 'performance_web_vitals'
BRAND_ENTITY_SIGNALS_COLLECTOR = 'brand_entity_signals'
LOCAL_BUSINESS_PRESENCE_COLLECTOR = 'local_business_presence'
AI_SEARCH_READINESS_COLLECTOR = 'ai_search_readiness'
MOBILE_PARITY_COLLECTOR = 'mobile_parity'
RENDERING_STRATEGY_COLLECTOR = 'rendering_strategy'

# The collectors summarised into site.json `deterministic_signals`, in this order.
SITE_SUMMARY_COLLECTOR_NAMES = (SITEMAP_ROBOTS_COLLECTOR, CANONICALS_REDIRECTS_COLLECTOR, HTTPS_SECURITY_HEADERS_COLLECTOR,
                                STRUCTURED_DATA_COLLECTOR, HREFLANG_I18N_COLLECTOR, PERFORMANCE_WEB_VITALS_COLLECTOR,
                                BRAND_ENTITY_SIGNALS_COLLECTOR, LOCAL_BUSINESS_PRESENCE_COLLECTOR,
                                AI_SEARCH_READINESS_COLLECTOR, MOBILE_PARITY_COLLECTOR, RENDERING_STRATEGY_COLLECTOR,
                                CODE_EXPLORATION_COLLECTOR)
# Collector-specific result keys copied into a collector's summary when its result has them.
SITE_SUMMARY_KEPT_RESULT_KEYS = ('robots_files', 'sitemap_files', 'redirects', 'redirect_rules', 'project_modes',
                                 'route_modes', 'deployment_config', 'hosting', 'csr_only', 'initial_html_contains_content',
                                 'large_assets', 'same_as_urls', 'social_profiles', 'interpretation')


def collector_summary(result):
    """One collector's site.json summary: {found_signals, gaps: [gap id], **kept result keys}. A result that has
    `redirect_rules` but no `redirects` also gets them as `redirects` (one name for consumers)."""
    summary = {'found_signals': result.get('found_signals'), 'gaps': [g.get('id') for g in result.get('gaps', [])],
               **{key: result[key] for key in SITE_SUMMARY_KEPT_RESULT_KEYS if key in result}}
    if 'redirect_rules' in result and 'redirects' not in result:
        summary['redirects'] = result['redirect_rules']
    return summary


class ExplorationSignals:
    """The SEO signal collectors' results of one exploration run, as the site model reads them.

    results_by_collector_name   {collector name: result dict}, as CodebaseExplorationWorkflow collects them
                                (empty when the site model runs on its own, e.g. `python -m ...site_model_builder`)
    """

    def __init__(self, results_by_collector_name=None):
        self.results_by_collector_name = results_by_collector_name or {}

    def result_of(self, collector_name):
        """One collector's result dict, or None when it did not run (or its result is not a dict)."""
        result = self.results_by_collector_name.get(collector_name)
        return result if isinstance(result, dict) else None

    def routes(self):
        """The route collector's result ({routes: [...], ...}) exploration handed over, or None when exploration did
        not run it (the site model then discovers the routes itself: AcquireStage.routes_for_site_model)."""
        return self.results_by_collector_name.get(ROUTES_COLLECTOR)

    def deployment_config(self):
        """The deployment config the project profile collector found (vercel.json, netlify.toml, ...), or None."""
        return (self.results_by_collector_name.get(CODE_EXPLORATION_COLLECTOR) or {}).get('deployment_config')

    def same_as_urls(self):
        """The sameAs / profile URLs the brand entity collector found ([] when none)."""
        return (self.results_by_collector_name.get(BRAND_ENTITY_SIGNALS_COLLECTOR) or {}).get('same_as_urls') or []

    def large_assets(self):
        """The large static assets the performance collector found ([] when none)."""
        return (self.results_by_collector_name.get(PERFORMANCE_WEB_VITALS_COLLECTOR) or {}).get('large_assets') or []

    def site_summary(self):
        """site.json `deterministic_signals`: {collector name: collector_summary(result)} for every collector in
        SITE_SUMMARY_COLLECTOR_NAMES that produced a result dict."""
        summary = {}
        for name in SITE_SUMMARY_COLLECTOR_NAMES:
            result = self.result_of(name)
            if result is not None:
                summary[name] = collector_summary(result)
        return summary


class SiteSignalSummary:
    """site.json `deterministic_signals` as the writers of later files and the later stages read it.

    by_collector_name   {collector name: {found_signals, gaps: [gap id], ...kept result keys}}
    """

    def __init__(self, by_collector_name=None):
        self.by_collector_name = by_collector_name or {}

    @classmethod
    def from_site(cls, site):
        """The summary inside site facts (site.json, or the site facts merged with the exploration shards)."""
        return cls((site or {}).get('deterministic_signals') or {})

    def result_of(self, collector_name):
        """One collector's summary dict, or None when it is not in the summary."""
        result = self.by_collector_name.get(collector_name)
        return result if isinstance(result, dict) else None

    def gap_codes_by_collector(self):
        """{collector name: [gap id] or None} for every summarised collector (ctx['site_gaps'] of a page)."""
        return {name: (summary or {}).get('gaps') for name, summary in self.by_collector_name.items()
                if isinstance(summary, dict)}

    def route_render_modes(self):
        """{route: [render mode]} from the rendering strategy collector (ssg / isr / ssr / csr per route)."""
        rows = (self.by_collector_name.get(RENDERING_STRATEGY_COLLECTOR) or {}).get('route_modes') or []
        return {row.get('route'): row.get('modes') or [] for row in rows}

    def is_client_side_rendering_only(self):
        """Does the source show client-side rendering only (no SSR / SSG)?"""
        return (self.by_collector_name.get(RENDERING_STRATEGY_COLLECTOR, {})).get('csr_only')

    def rendering_overview(self):
        """{project_modes, csr_only, interpretation} of the rendering strategy collector (values None when absent)."""
        rendering = self.by_collector_name.get(RENDERING_STRATEGY_COLLECTOR) or {}
        return {key: rendering.get(key) for key in ('project_modes', 'csr_only', 'interpretation')}

    def redirects(self):
        """The redirect rules the canonicals / redirects collector found in the repository, or None."""
        return (self.by_collector_name.get(CANONICALS_REDIRECTS_COLLECTOR) or {}).get('redirects')

    def deployment_config(self):
        """The deployment config the project profile collector found, or None."""
        return (self.by_collector_name.get(CODE_EXPLORATION_COLLECTOR) or {}).get('deployment_config')


def reported_gap_codes(gap_codes_by_collector, collector_name):
    """The gap codes (strings) one collector reported, from {collector name: [gap code]}; None when the collector is
    not in it (it did not run or was not summarised), [] when its entry is not a list."""
    if not isinstance(gap_codes_by_collector, dict):
        return None
    codes = gap_codes_by_collector.get(collector_name)
    if codes is None:
        return None
    return [code for code in codes if isinstance(code, str)] if isinstance(codes, list) else []


def gap_codes(gap_codes_by_collector, collector_name):
    """The gap codes (strings) one collector reported ([] when none or when it did not run)."""
    return reported_gap_codes(gap_codes_by_collector, collector_name) or []
