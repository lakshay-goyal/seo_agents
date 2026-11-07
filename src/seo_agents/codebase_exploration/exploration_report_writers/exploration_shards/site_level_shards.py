"""performance.json, performance_history.json, site.json and summary.json: site-wide facts and the planner summary."""

from __future__ import annotations

from collections import Counter

from seo_agents.codebase_exploration.exploration_report_writers.report_schema_validation import EXPLORATION_SCHEMA_VERSION
from seo_agents.codebase_exploration.exploration_report_writers.exploration_shards.shard_json_formatting import drop_empty_values_and_zero_counts, compact_or_indented_json, estimated_token_count

SUMMARY_TOKEN_BUDGET = 4000


class SiteLevelShardsMixin:
    """ExplorationShardBuilder shards for performance.json, site.json and summary.json."""

    def performance(self):
        """Per route: lab (Lighthouse/PSI per device), field (CrUX), budgets, comparison with the previous run and the
        browser probe; site-wide: field origin, CrUX history trend, budgets used, totals, large assets."""
        routes, runtime = {}, {}
        for page in self.pages:
            perf = page.get('performance')
            if perf:
                routes[self.rid[page['id']]] = perf
            probe = page.get('runtime_performance')
            if probe:
                runtime[self.rid[page['id']]] = probe
        large = ((self.deterministic.get('performance_web_vitals') or {}).get('large_assets') or [])[:30]
        ledger = (self.site.get('coverage') or {}).get('ledger') or {}
        states = Counter((row or {}).get('performance') for row in ledger.values())
        web_vitals = {k: v for k, v in (self.site.get('web_vitals') or {}).items() if k != 'history'}
        return {'schema': EXPLORATION_SCHEMA_VERSION, 'routes': routes, 'runtime': runtime, 'site': web_vitals,
                'states': dict(states), 'large_assets': large,
                'method': {'lab': 'Lighthouse CLI median of N runs per device (simulated throttling) or one PageSpeed Insights run',
                           'field': 'CrUX API p75 over 28 days of real Chrome users (url scope, else labelled origin scope)',
                           'runtime': 'browser-observed lab: one headless Chromium load per device on every rendered page '
                                      '(layout-shift sources, long animation frames, synthetic disclosure-widget clicks)',
                           'missing routes': 'not measured (Lighthouse/CrUX run on one representative page per template)'}}

    def performance_history(self):
        """The cross-run history (performance_history.py); always committed so the next run can compare."""
        return (self.site.get('web_vitals') or {}).get('history') or {'schema': 1, 'runs': []}

    def site_shard(self):
        site = self.site
        keep = ('canonical_host', 'hosting', 'served', 'url_manifest', 'i18n', 'hreflang', 'duplicates', 'link_health', 'broken_links',
                'blocked_links', 'redirected_links', 'click_depth', 'orphan_candidates', 'crawl_errors', 'limitations', 'serve')
        out = {k: site.get(k) for k in keep}
        signals = site.get('deterministic_signals') or {}
        out['redirects'] = (signals.get('canonicals_redirects') or {}).get('redirects')
        out['deployment_config'] = (signals.get('code_exploration') or {}).get('deployment_config') or (site.get('hosting') or {}).get('deployment_config')
        out['rendering'] = {k: (signals.get('rendering_strategy') or {}).get(k) for k in ('project_modes', 'csr_only', 'interpretation')}
        served = dict(out.get('served') or {})
        served.pop('home_headers', None)  # kept on the in-memory model; security headers summarised below
        out['served'] = served
        out['schema'] = EXPLORATION_SCHEMA_VERSION
        return out

    def summary(self, issues):
        fp = self.site.get('framework') or {}
        body = {'schema': EXPLORATION_SCHEMA_VERSION, 'site': {'framework': fp.get('primary'), 'canonical_host': self.site.get('canonical_host'),
                                                               'hosting': (self.site.get('hosting') or {}).get('value'), 'routes': len(self.pages)},
                'issues': issues,
                'how_to_use': 'Assign issues by id. Each worker loads only the shard named in issue.facts (1-3k tokens). Apply an EDIT '
                              'only when edit.verify == "grounded"; otherwise open evidence/<edit.evidence>.json or escalate. '
                              'scope "shell"/"layout"/"template" edits change every route in shared_by.'}
        while estimated_token_count(compact_or_indented_json(drop_empty_values_and_zero_counts(body))) > SUMMARY_TOKEN_BUDGET and len(body['issues']) > 5:
            body['issues'] = body['issues'][:-1]
            body['truncated'] = True
        return body
