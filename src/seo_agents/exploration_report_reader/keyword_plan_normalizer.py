"""Turns the keyword research output (keyword_map.json) into the shape the step-5 checks read."""

from __future__ import annotations

import re


def _keyword_list(items, limit=12):
    out = []
    for item in items or []:
        text = re.sub(r'\s+', ' ', item).strip() if isinstance(item, str) else ''
        if text and text.lower() not in {o.lower() for o in out}:
            out.append(text)
    return out[:limit]


def _url_without_host_or_final_slash(url):
    """Drop an http(s) scheme+host, then a final '/'; the ?query and #fragment are kept."""
    if not isinstance(url, str) or not url:
        return None
    path = re.sub(r'^https?://[^/]+', '', url.strip()) or '/'
    return path if path == '/' else path.rstrip('/') or '/'


def normalize_keyword_plan(plan):
    """PageKeywordPlan dict (keyword_research/keyword_domain_models.py) -> the shape the checks read. None stays None."""
    if not isinstance(plan, dict):
        return None
    primary = plan.get('primary')
    primary = re.sub(r'\s+', ' ', primary).strip().lower() if isinstance(primary, str) and primary.strip() else None
    cluster = plan.get('cluster') if isinstance(plan.get('cluster'), dict) else {}
    return {
        'page_id': plan.get('page_id'), 'url': plan.get('url'), 'intent': plan.get('intent'),
        'journey_stage': plan.get('journey_stage'), 'primary': primary,
        'secondary': [k.lower() for k in _keyword_list(plan.get('secondary')) if k.lower() != primary],
        'questions': _keyword_list(plan.get('questions'), 8),
        'conversational': _keyword_list(plan.get('conversational'), 6),
        'short_tail': [k.lower() for k in _keyword_list(plan.get('short_tail'))],
        'cluster': {'role': cluster.get('role'), 'pillar_url': _url_without_host_or_final_slash(cluster.get('pillar_url')),
                    'related_urls': [u for u in (_url_without_host_or_final_slash(x) for x in cluster.get('related_urls') or []) if u]},
        'competitor_urls': _keyword_list(plan.get('competitor_urls'), 10),
        'content_gaps': _keyword_list(plan.get('content_gaps'), 10),
        'iterations': plan.get('iterations'), 'status': plan.get('status') or 'complete',
    }


def keyword_research_meta(reports):
    kmap = reports.keyword_map or {}
    if not kmap:
        return None
    return {'schema': kmap.get('schema'), 'market': kmap.get('market'), 'generated_at': kmap.get('generated_at'),
            'source': 'seo_reports/keywords/keyword_map.json',
            'business': {k: (kmap.get('business') or {}).get(k) for k in ('brand', 'site_type', 'offering')}
            if isinstance(kmap.get('business'), dict) else None}
