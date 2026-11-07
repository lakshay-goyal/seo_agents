"""Settings of the off-page stage: the scoring weights, decision thresholds and per-run budgets (SEO_OFFPAGE_*).

The six credibility weights are PRIORITISATION HEURISTICS chosen for this tool, not Google ranking factors. They can
be changed with SEO_OFFPAGE_SCORE_WEIGHTS='{"topical_relevance": 0.4, ...}' (unknown names are ignored, negative
values are dropped, the rest is renormalised to sum to 1). An invalid value is logged and the defaults are used.

Budgets keep a run polite and cheap: every web search, page fetch and model call is bounded.
"""

from __future__ import annotations

from dataclasses import dataclass, field
import json
import os

from seo_agents.external_service_clients.keyword_data_apis.provider_env_settings import env_number
from seo_agents.shared.workflow_support.step_logger import log

DEFAULT_SCORE_WEIGHTS = {
    'topical_relevance': 0.30,
    'editorial_quality': 0.20,
    'organic_visibility': 0.15,
    'audience_geo_relevance': 0.15,
    'link_profile_quality': 0.10,
    'trust_transparency': 0.10,
}


def score_weights_from_env(raw=None):
    raw = os.getenv('SEO_OFFPAGE_SCORE_WEIGHTS') if raw is None else raw
    if not raw or not raw.strip():
        return dict(DEFAULT_SCORE_WEIGHTS)
    try:
        given = json.loads(raw)
        weights = {k: float(given.get(k, v)) for k, v in DEFAULT_SCORE_WEIGHTS.items()}
    except (ValueError, TypeError, AttributeError):
        log('off-page: ignoring invalid SEO_OFFPAGE_SCORE_WEIGHTS (expected a JSON object of numbers)')
        return dict(DEFAULT_SCORE_WEIGHTS)
    weights = {k: v for k, v in weights.items() if v >= 0}
    total = sum(weights.values())
    if total <= 0:
        log('off-page: SEO_OFFPAGE_SCORE_WEIGHTS sum to 0; using the defaults')
        return dict(DEFAULT_SCORE_WEIGHTS)
    return {k: round(v / total, 4) for k, v in weights.items()}


@dataclass
class OffPageSettings:
    score_weights: dict = field(default_factory=score_weights_from_env)
    # decision thresholds (opportunity_prioritizer.py)
    ready_score: float = 55.0               # score at or above which a low-risk, well-matched prospect is outreach-ready
    minimum_score: float = 30.0             # below this a prospect is not worth anyone's time
    minimum_confidence: float = 0.45        # share of the weight with data; below -> requires additional verification
    strong_match: float = 0.22              # topical similarity of the best client page: good enough to pitch as is
    weak_match: float = 0.10                # below: no suitable page -> new content research
    # budgets per run
    max_search_queries: int = 20
    max_results_per_query: int = 8
    max_page_fetches: int = 60
    max_outbound_link_checks: int = 120
    max_prospects_per_strategy: int = 25
    max_outreach_drafts: int = 10
    max_competitors: int = 5
    # outreach compliance (outreach_ledger/outreach_compliance_policy.py)
    follow_up_limit: int = 1
    follow_up_after_days: int = 7
    domain_cooldown_days: int = 90
    lost_after_failed_checks: int = 2       # an unreachable page is "lost" only after this many failed checks in a row

    @classmethod
    def from_env(cls):
        number = lambda name, default, cast=float: env_number(name, default, cast)
        return cls(ready_score=number('SEO_OFFPAGE_READY_SCORE', 55.0),
                   minimum_score=number('SEO_OFFPAGE_MIN_SCORE', 30.0),
                   max_search_queries=number('SEO_OFFPAGE_MAX_SEARCH_QUERIES', 20, int),
                   max_page_fetches=number('SEO_OFFPAGE_MAX_PAGE_FETCHES', 60, int),
                   max_outbound_link_checks=number('SEO_OFFPAGE_MAX_LINK_CHECKS', 120, int),
                   max_prospects_per_strategy=number('SEO_OFFPAGE_MAX_PROSPECTS_PER_STRATEGY', 25, int),
                   max_outreach_drafts=number('SEO_OFFPAGE_MAX_OUTREACH_DRAFTS', 10, int),
                   max_competitors=number('SEO_OFFPAGE_MAX_COMPETITORS', 5, int),
                   follow_up_limit=number('SEO_OFFPAGE_FOLLOW_UP_LIMIT', 1, int),
                   follow_up_after_days=number('SEO_OFFPAGE_FOLLOW_UP_DAYS', 7, int),
                   domain_cooldown_days=number('SEO_OFFPAGE_DOMAIN_COOLDOWN_DAYS', 90, int))
