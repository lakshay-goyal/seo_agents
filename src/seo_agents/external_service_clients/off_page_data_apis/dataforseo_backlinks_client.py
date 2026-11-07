"""DataForSEO Backlinks API (v3, live endpoints) for competitor link-gap and broken-link research.

Reuses the keyword stage's DataForSEOClient for auth (DATAFORSEO_LOGIN / DATAFORSEO_PASSWORD), the cached retrying
transport and the SEO_KEYWORD_MAX_SPEND cap. The Backlinks API is a separate DataForSEO subscription: without it the
API answers with an error status, which surfaces as ProviderError and is recorded as "data unavailable" (never as
"no backlinks").

Endpoints (https://docs.dataforseo.com/v3/backlinks/overview/):
    backlinks/domain_intersection/live   domains linking to every given target ("1".."20"), minus exclude_targets
    backlinks/competitors/live           domains sharing part of a target's backlink profile (`intersections`)
    backlinks/backlinks/live             individual backlinks (url_from, url_to, anchor, dofollow, attributes, ...)
    backlinks/summary/live               one target's rank, referring domains, spam score

All numbers are third-party estimates of DataForSEO's own crawler, not Google's link graph.
"""

from __future__ import annotations

from seo_agents.external_service_clients.keyword_data_apis.cached_http_transport import ProviderError
from seo_agents.external_service_clients.keyword_data_apis.dataforseo_client import DataForSEOClient

EP_DOMAIN_INTERSECTION = 'backlinks/domain_intersection/live'
EP_BACKLINK_COMPETITORS = 'backlinks/competitors/live'
EP_BACKLINKS = 'backlinks/backlinks/live'
EP_SUMMARY = 'backlinks/summary/live'
MAX_INTERSECTION_TARGETS = 20
MAX_EXCLUDE_TARGETS = 10


def bare_domain(value):
    text = (value or '').strip().lower()
    text = text.split('://', 1)[-1].split('/', 1)[0]
    return text.removeprefix('www.')


class DataForSeoBacklinksClient:
    """Tool: backlink-profile data for competitor gap and broken-link discovery (third-party estimates)."""

    name = 'dataforseo_backlinks'

    def __init__(self, dataforseo: DataForSEOClient):
        self.dataforseo = dataforseo

    @classmethod
    def from_env(cls, transport):
        return cls(DataForSEOClient.from_env(transport))

    @property
    def available(self):
        return self.dataforseo.available

    def _items(self, endpoint, task):
        result = self.dataforseo.post(endpoint, task)
        return DataForSEOClient.items(result)

    def domain_intersection(self, competitor_domains, exclude_domain, *, limit=100):
        """Referring domains that link to ALL of `competitor_domains` but not to `exclude_domain` (the link gap).

        Returns [{'referring_domain', 'per_target': {competitor: {...metrics}}, 'intersections'}]."""
        targets = [bare_domain(d) for d in competitor_domains if bare_domain(d)][:MAX_INTERSECTION_TARGETS]
        if len(targets) < 1:
            raise ProviderError('dataforseo_backlinks: domain_intersection needs at least one competitor')
        task = {'targets': {str(i + 1): t for i, t in enumerate(targets)}, 'limit': min(max(limit, 1), 1000),
                'exclude_targets': [bare_domain(exclude_domain)][:MAX_EXCLUDE_TARGETS] if exclude_domain else [],
                'include_subdomains': True, 'exclude_internal_backlinks': True, 'backlinks_status_type': 'live',
                'intersection_mode': 'all' if len(targets) > 1 else 'partial'}
        out = []
        for item in self._items(EP_DOMAIN_INTERSECTION, task):
            intersection = (item or {}).get('domain_intersection') if isinstance(item, dict) else None
            if not isinstance(intersection, dict):
                continue   # malformed item: skipped, never guessed
            per_target = {}
            referring = None
            for key, row in intersection.items():
                if not isinstance(row, dict) or not key.isdigit() or int(key) > len(targets):
                    continue
                referring = referring or row.get('target')
                per_target[targets[int(key) - 1]] = {name: row.get(name) for name in (
                    'rank', 'backlinks', 'first_seen', 'backlinks_spam_score', 'referring_domains', 'referring_ips',
                    'referring_links_attributes', 'referring_links_countries', 'broken_backlinks')}
            if referring:
                summary = item.get('summary') if isinstance(item.get('summary'), dict) else {}
                out.append({'referring_domain': bare_domain(referring), 'per_target': per_target,
                            'intersections': summary.get('intersections_count')})
        return out

    def backlink_competitors(self, domain, *, limit=20):
        """Domains that share referring domains with `domain`: [{'domain', 'rank', 'intersections'}]."""
        items = self._items(EP_BACKLINK_COMPETITORS, {'target': bare_domain(domain), 'limit': min(max(limit, 1), 1000),
                                                      'main_domain': True, 'exclude_large_domains': True})
        return [{'domain': bare_domain(i.get('target')), 'rank': i.get('rank'), 'intersections': i.get('intersections')}
                for i in items if isinstance(i, dict) and i.get('target')]

    def backlinks(self, target, *, limit=100, only_broken_targets=False, referring_domain=None):
        """Individual live backlinks to `target` (domain or page). only_broken_targets keeps links whose destination
        answers 4xx (the classic broken-link-building source: pages still linking to a competitor's dead URL)."""
        filters = []
        if only_broken_targets:
            filters = [['url_to_status_code', '>=', 400], 'and', ['url_to_status_code', '<', 500]]
        if referring_domain:
            condition = ['domain_from', '=', bare_domain(referring_domain)]
            filters = filters + ['and', condition] if filters else [condition]
        task = {'target': target if '/' in target.split('://', 1)[-1] else bare_domain(target),
                'limit': min(max(limit, 1), 1000), 'mode': 'as_is', 'backlinks_status_type': 'live'}
        if filters:
            task['filters'] = filters
        rows = []
        for item in self._items(EP_BACKLINKS, task):
            if not isinstance(item, dict):
                continue
            rows.append({name: item.get(name) for name in (
                'url_from', 'url_to', 'domain_from', 'anchor', 'dofollow', 'attributes', 'is_broken', 'first_seen',
                'last_seen', 'domain_from_rank', 'page_from_title', 'page_from_language', 'url_to_status_code',
                'backlink_spam_score', 'semantic_location')})
        return rows

    def domain_summary(self, domain):
        """{'rank', 'backlinks', 'referring_domains', 'referring_ips', 'backlinks_spam_score', ...} or {}."""
        result = self.dataforseo.post(EP_SUMMARY, {'target': bare_domain(domain), 'include_subdomains': True})
        block = (result or [{}])[0] or {}
        return {name: block.get(name) for name in ('rank', 'backlinks', 'referring_domains', 'referring_main_domains',
                                                   'referring_ips', 'referring_subnets', 'backlinks_spam_score',
                                                   'broken_backlinks', 'referring_links_attributes')}
