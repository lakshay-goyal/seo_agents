"""Keyless web search fallback for the content studio: organic results from the html.duckduckgo.com results page.

Used by SerpSource (serp_source.py) only when no SERP provider (DataForSEO) credentials are set.
"""

from __future__ import annotations

import html as html_lib
import re
import time
from urllib.parse import parse_qs, quote_plus

from seo_agents.seo_optimization.new_article_generation.competitor_fetcher import CompetitorFetcher
from seo_agents.shared.workflow_support.url_host_names import url_netloc_without_www

RESULT_LINK = re.compile(r'class="result__a"[^>]*href="([^"]+)"[^>]*>(.*?)</a>', re.S)


class DuckDuckGoWebSearch:
    """Tool: keyless web search fallback -> [{'position', 'url', 'domain', 'title'}] (organic results only).

    Reads the html.duckduckgo.com results page (its robots.txt allows crawling); one request per keyword, cached by the
    CompetitorFetcher cache, 1.5 s between live requests, so a run makes only a handful of polite queries."""

    endpoint = 'https://html.duckduckgo.com/html/?q='

    def __init__(self, get=None, *, cache=None, delay=1.5, fetcher=None):
        self.fetcher = fetcher or CompetitorFetcher(get=get, cache=cache)
        self.delay = delay
        self._last = 0.0

    def search(self, keyword, limit=10):
        url = self.endpoint + quote_plus(keyword)
        cache = self.fetcher.cache
        key = cache.key('GET', url) if cache else None
        page = cache.get(key) if key else None
        if not page:
            wait = self.delay - (time.time() - self._last)
            if wait > 0:
                time.sleep(wait)
            self._last = time.time()
            page = self.fetcher.fetch(url)
            if key and page.get('html') and 'result__a' in page['html']:
                cache.set(key, page, endpoint='websearch')
        if page.get('error'):
            raise RuntimeError(page['error'])
        results = []
        for href, title in RESULT_LINK.findall(page.get('html') or ''):
            href = html_lib.unescape(href)
            target = parse_qs(href.split('?', 1)[1]).get('uddg', [None])[0] if 'uddg=' in href else href
            if not target or not target.startswith('http') or 'duckduckgo.com' in target:
                continue
            results.append({'position': len(results) + 1, 'url': target, 'domain': url_netloc_without_www(target),
                            'title': html_lib.unescape(re.sub(r'<[^>]+>', '', title)).strip()})
            if len(results) >= limit:
                break
        return results
