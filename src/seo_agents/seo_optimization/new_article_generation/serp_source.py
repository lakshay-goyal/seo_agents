"""Top organic results + People Also Ask for a keyword, used by competitor research to find competitor pages.

SerpSource  top organic results + People Also Ask for a keyword through the keyword-research KeywordDataAggregator
            (DataForSEO). Without provider credentials it falls back to DuckDuckGoWebSearch (keyless, robots-allowed
            html.duckduckgo.com results page, cached); SEO_CONTENT_SEARCH=0 turns the fallback off.
"""

from __future__ import annotations

from urllib.parse import urlparse

from seo_agents.shared.errors.error_reporting import describe_error
from seo_agents.shared.workflow_support.step_logger import log
from seo_agents.shared.workflow_support.url_host_names import host_without_www
from seo_agents.seo_optimization.new_article_generation.competitor_fetcher import env_on
from seo_agents.seo_optimization.new_article_generation.duckduckgo_web_search import DuckDuckGoWebSearch

PLATFORM_AND_COMMUNITY_DOMAINS = ('youtube.com', 'reddit.com', 'quora.com', 'wikipedia.org', 'linkedin.com', 'facebook.com', 'x.com',
                                  'twitter.com', 'pinterest.com', 'amazon.', 'stackoverflow.com', 'github.com')


class SerpSource:
    """Tool: top_search_results(keyword, market) -> {'results': [{position, url, domain, title}], 'people_also_ask',
    'error'}.

    Uses the keyword-research KeywordDataAggregator (DataForSEO SERP, shared on-disk cache with keyword research)."""

    def __init__(self, toolkit=None, *, enabled=None, web_search=None):
        self.enabled = env_on('SEO_CONTENT_FETCH') if enabled is None else enabled
        self._toolkit = toolkit
        self._loaded = toolkit is not None
        self.web_search = web_search if web_search is not None else (DuckDuckGoWebSearch() if env_on('SEO_CONTENT_SEARCH') else False)

    def web_search_fallback_results(self, keyword, own_domain, limit):
        """Results from the keyless web search (DuckDuckGoWebSearch) when no SERP provider is configured; the
        client's own domain is dropped and platform / community domains are flagged as aggregators."""
        if not self.web_search:
            return {'results': [], 'people_also_ask': [], 'error': 'no SERP provider (DataForSEO credentials not set)'}
        try:
            found = self.web_search.search(keyword, limit=limit + 6)
        except Exception as error:  # noqa: BLE001
            return {'results': [], 'people_also_ask': [], 'error': f'web search: {describe_error(error, 160)}'}
        own = host_without_www(urlparse(own_domain).netloc or own_domain) if own_domain else None
        results = [{**r, 'aggregator': any(a in r['domain'] for a in PLATFORM_AND_COMMUNITY_DOMAINS)} for r in found
                   if not (own and r['domain'] == own)]
        return {'results': results[:limit], 'people_also_ask': [], 'features': [], 'error': None, 'provider': 'web_search'}

    @property
    def toolkit(self):
        if not self._loaded:
            self._loaded = True
            try:
                from seo_agents.keyword_research.keyword_data_collection.keyword_data_aggregator import KeywordDataAggregator
                toolkit = KeywordDataAggregator.from_env()
                self._toolkit = toolkit if getattr(toolkit, 'dataforseo', None) else None
            except Exception as error:  # noqa: BLE001
                log('content studio: SERP provider unavailable: ' + type(error).__name__)
                self._toolkit = None
        return self._toolkit

    def top_search_results(self, keyword, market=None, *, own_domain=None, limit=8):
        if not self.enabled or not keyword:
            return {'results': [], 'people_also_ask': [], 'error': 'SERP disabled' if not self.enabled else 'no keyword'}
        toolkit = self.toolkit
        if toolkit is None:
            return self.web_search_fallback_results(keyword, own_domain, limit)
        from seo_agents.keyword_research.keyword_domain_models import Market
        from seo_agents.keyword_research.keyword_data_collection import derived_keyword_metrics
        try:
            snapshot = toolkit.serp(keyword, market or Market())
        except Exception as error:  # noqa: BLE001
            return {'results': [], 'people_also_ask': [], 'error': describe_error(error, 160)}
        if snapshot is None:
            return {'results': [], 'people_also_ask': [], 'error': 'SERP returned nothing'}
        own = derived_keyword_metrics.host_without_www_or_empty(own_domain) if own_domain else None
        results = []
        for r in snapshot.results:
            if r.result_type != 'organic' or not r.url or (own and derived_keyword_metrics.matches_domain(r.domain, [own])):
                continue
            results.append({'position': r.position, 'url': r.url, 'domain': r.domain, 'title': r.title,
                            'aggregator': derived_keyword_metrics.is_aggregator(r.domain)})
        return {'results': results[:limit], 'people_also_ask': list(snapshot.people_also_ask or [])[:10],
                'features': list(snapshot.features or []), 'error': None}
