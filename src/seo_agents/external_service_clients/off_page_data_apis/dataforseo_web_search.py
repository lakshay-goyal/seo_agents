"""DataForSEO SERP as a web search for off-page discovery: search(query, limit) -> organic results.

Same result shape as the keyless DuckDuckGoWebSearch fallback ({'position', 'url', 'domain', 'title'}), so the
off-page stage can use either. Paid per query (SEO_KEYWORD_MAX_SPEND caps the run total).
"""

from __future__ import annotations

from dataclasses import dataclass

from seo_agents.external_service_clients.keyword_data_apis.dataforseo_client import DataForSEOClient
from seo_agents.shared.workflow_support.url_host_names import url_netloc_without_www


@dataclass(frozen=True)
class SearchMarket:
    location_code: int = 2840
    language_code: str = 'en'


class DataForSeoWebSearch:
    """Tool: organic Google results for one query through DataForSEO SERP (live, advanced)."""

    name = 'dataforseo_serp'

    def __init__(self, dataforseo: DataForSEOClient, market: SearchMarket | None = None):
        self.dataforseo = dataforseo
        self.market = market or SearchMarket()

    @property
    def available(self):
        return self.dataforseo.available

    def search(self, query, limit=10):
        block = self.dataforseo.serp(query, self.market, depth=max(10, limit)) or {}
        results = []
        for item in block.get('items') or []:
            if item.get('type') != 'organic' or not item.get('url'):
                continue
            results.append({'position': len(results) + 1, 'url': item['url'], 'domain': url_netloc_without_www(item['url']),
                            'title': item.get('title') or ''})
            if len(results) >= limit:
                break
        return results
