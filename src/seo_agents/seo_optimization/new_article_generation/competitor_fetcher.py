"""Fetch one public competitor page for the content studio (robots-aware, cached, HTML only).

CompetitorFetcher  GET one public HTML page: robots.txt respected (per host, cached), redirects followed, HTML only,
                   size-capped, cached on disk for SEO_CONTENT_CACHE_TTL_DAYS (default 7: competitor content must be
                   fresh). Errors are returned as {'url', 'error'}; nothing raises.

The live SERP that names the competitors comes from serp_source.py (SerpSource) and, without provider credentials,
from duckduckgo_web_search.py (DuckDuckGoWebSearch).

Env:
    SEO_CONTENT_FETCH            '0' turns every network fetch off (default on)
    SEO_CONTENT_CACHE_DIR        cache directory (default .cache/onpage_content)
    SEO_CONTENT_CACHE_TTL_DAYS   cache lifetime in days (default 7)
    SEO_CONTENT_MAX_BYTES        largest HTML body read (default 2 MB)
"""

from __future__ import annotations

from datetime import datetime, timezone
import os
from urllib.parse import urlparse
from urllib.robotparser import RobotFileParser

from seo_agents.shared.errors.error_reporting import describe_error

COMPETITOR_FETCHER_USER_AGENT = 'seo-agents-content-research/0.1 (+competitor content analysis)'
ROBOTS_AGENT = 'seo-agents-content-research'


def env_on(name, default=True):
    raw = (os.getenv(name) or '').strip().lower()
    return default if not raw else raw not in {'0', 'false', 'no', 'off'}


def now_iso():
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace('+00:00', 'Z')


class CompetitorFetcher:
    """Tool: fetch(url) -> {'url', 'final_url', 'status', 'html', 'last_modified', 'fetched_at'} | {'url', 'error'}.

    `get(url) -> (status, final_url, headers, text)` can be injected (tests); the default uses httpx."""

    def __init__(self, get=None, *, cache=None, enabled=None, max_bytes=None, timeout=15.0):
        self.enabled = env_on('SEO_CONTENT_FETCH') if enabled is None else enabled
        self.max_bytes = int(max_bytes or os.getenv('SEO_CONTENT_MAX_BYTES') or 2_000_000)
        self.timeout = timeout
        self._get = get
        self._client = None
        self.cache = None if cache is False else (cache if cache is not None else self._default_cache())  # False = no cache
        self._robots = {}
        self.fetched = 0

    @staticmethod
    def _default_cache():
        from seo_agents.external_service_clients.keyword_data_apis.provider_env_settings import env_number
        from seo_agents.shared.workflow_support.json_file_cache import JsonFileCache
        return JsonFileCache(os.getenv('SEO_CONTENT_CACHE_DIR') or '.cache/onpage_content',
                             env_number('SEO_CONTENT_CACHE_TTL_DAYS', 7.0), True)

    # ---------------------------------------------------------------- transport
    def get(self, url):
        if self._get is not None:
            return self._get(url)
        import httpx
        if self._client is None:
            self._client = httpx.Client(timeout=self.timeout, follow_redirects=True,
                                        headers={'User-Agent': COMPETITOR_FETCHER_USER_AGENT, 'Accept': 'text/html,application/xhtml+xml'})
        with self._client.stream('GET', url) as response:
            chunks, size = [], 0
            for chunk in response.iter_bytes():
                chunks.append(chunk)
                size += len(chunk)
                if size >= self.max_bytes:
                    break
            body = b''.join(chunks)[:self.max_bytes]
            charset = response.charset_encoding or 'utf-8'
            return (response.status_code, str(response.url), dict(response.headers),
                    body.decode(charset, errors='replace'))

    def allowed(self, url):
        """robots.txt check for our user agent (unreachable robots.txt = allowed, as crawlers do)."""
        parts = urlparse(url)
        origin = parts.scheme + '://' + parts.netloc
        if origin not in self._robots:
            parser = RobotFileParser()
            try:
                status, _, _, text = self.get(origin + '/robots.txt')
                parser.parse(text.splitlines() if status < 400 else [])
            except Exception:  # noqa: BLE001 - robots unreachable: treat as allow-all
                parser.parse([])
            self._robots[origin] = parser
        return self._robots[origin].can_fetch(ROBOTS_AGENT, url)

    # ---------------------------------------------------------------- fetch
    def fetch(self, url):
        if not isinstance(url, str) or not url.startswith(('http://', 'https://')):
            return {'url': url, 'error': 'not an absolute http(s) URL'}
        if not self.enabled:
            return {'url': url, 'error': 'fetching disabled (SEO_CONTENT_FETCH=0)'}
        key = self.cache.key('GET', url) if self.cache else None
        if key:
            hit = self.cache.get(key)
            if hit:
                return {**hit, 'cached': True}
        try:
            if not self.allowed(url):
                return {'url': url, 'error': 'disallowed by robots.txt'}
            status, final_url, headers, text = self.get(url)
        except Exception as error:  # noqa: BLE001 - one competitor must not stop the run
            return {'url': url, 'error': describe_error(error, 160)}
        lowered = {k.lower(): v for k, v in (headers or {}).items()}
        if status >= 400:
            return {'url': url, 'error': f'HTTP {status}'}
        if 'html' not in (lowered.get('content-type') or 'text/html').lower():
            return {'url': url, 'error': 'not HTML: ' + str(lowered.get('content-type'))[:60]}
        page = {'url': url, 'final_url': final_url, 'status': status, 'html': text,
                'last_modified': lowered.get('last-modified'), 'fetched_at': now_iso()}
        self.fetched += 1
        if key:
            self.cache.set(key, page, endpoint=url.split('?')[0])
        return page
