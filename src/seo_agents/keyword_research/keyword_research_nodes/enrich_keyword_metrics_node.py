"""EnrichKeywordMetricsNode ('enrich'): page loop step 3, provider metrics for the batch plus Google Trends comparisons.

toolkit.enrich() measures the keywords not already known (competitor keywords may be enriched up front), then
toolkit.compare_trends() runs in groups of TREND_GROUP (5) for keywords still missing a trend or region interest.
merge_trends() folds the trend data into the evidence and never overwrites a metric that is already known.
"""

from __future__ import annotations

from dataclasses import replace

from seo_agents.external_service_clients.keyword_data_apis.google_trends_client import BATCH as TRENDS_BATCH
from seo_agents.keyword_research.keyword_domain_models import KeywordEvidence, Metric, Provenance
from seo_agents.shared.workflow_support.utc_timestamp import utc_now_iso_with_offset
from seo_agents.keyword_research.keyword_text_normalization import normalize
from seo_agents.shared.errors.error_reporting import attempt

TREND_GROUP = TRENDS_BATCH   # Google Trends compares at most 5 terms per request
NOT_METRICS = {'provenance', 'error', 'errors', 'keyword', 'batch'}


def merge_trends(evidence, data, market):
    """Fold toolkit.compare_trends() output for one keyword into its evidence (never overwrites a known metric)."""
    if not isinstance(data, dict):
        return
    provenance = data.get('provenance') if isinstance(data.get('provenance'), Provenance) else \
        Provenance(provider='google_trends', endpoint='compare_trends', retrieved_at=utc_now_iso_with_offset(), location=market.country,
                   language=market.language_code)
    for key in ('error', 'errors'):
        if data.get(key):
            evidence.errors += data[key] if isinstance(data[key], list) else [str(data[key])]
    for key, value in data.items():
        if key in NOT_METRICS:
            continue
        found = value if isinstance(value, Metric) else Metric(value=value, provenance=provenance)
        current = evidence.metrics.get(key)
        if found.value is not None and (current is None or current.value is None):
            evidence.metrics[key] = found


class EnrichKeywordMetricsNode:
    """Page loop: metrics for the batch (toolkit.enrich) + trend comparisons in groups of 5."""

    def __init__(self, components):
        """components: KeywordResearchComponents, gives the (lazily built) toolkit."""
        self.components = components

    def __call__(self, state):
        page, market, toolkit = state['page'], state['market'], self.components.toolkit
        evidence, errors = dict(state.get('evidence') or {}), list(state.get('errors') or [])
        batch = [c.keyword for c in state.get('batch') or []]
        keywords = [k for k in batch if k not in evidence]   # competitor keywords may be enriched already
        found = {}
        if keywords:
            found = attempt(lambda: {normalize(k): v for k, v in (toolkit.enrich(keywords, market, page=page) or {}).items()},
                            'enrich', errors, {})
        fresh = {}
        for keyword in batch:
            if keyword in evidence:
                known = evidence[keyword]
                fresh[keyword] = replace(known, metrics=dict(known.metrics), errors=list(known.errors))
            else:
                fresh[keyword] = found.get(keyword) or KeywordEvidence(keyword=keyword,
                                                                       errors=['no evidence returned by any provider'])
        need_trends = [k for k in batch if fresh[k].value('trend_direction') is None or fresh[k].value('region_interest') is None]
        for start_at in range(0, len(need_trends), TREND_GROUP):
            group = need_trends[start_at:start_at + TREND_GROUP]
            trends = attempt(lambda: {normalize(k): v for k, v in (toolkit.compare_trends(group, market) or {}).items()},
                             'compare_trends', errors, None)
            if trends is None:
                continue
            for keyword in group:
                merge_trends(fresh[keyword], trends.get(keyword), market)
        return {'evidence': {**evidence, **fresh}, 'errors': errors}
