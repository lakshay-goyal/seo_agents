"""Retrying HTTP transport shared by every keyword provider, cached on disk (shared/workflow_support/json_file_cache.py).

Cache key = sha256(method, url, params, json payload). Credentials (headers, basic auth) are never part of the key
and never written to disk or logs.

Env:
    SEO_KEYWORD_CACHE           '0' disables the cache (default on)
    SEO_KEYWORD_CACHE_DIR       cache directory (default .cache/keyword_research)
    SEO_KEYWORD_CACHE_TTL_DAYS  entry lifetime in days (default 14)
"""

from __future__ import annotations

from dataclasses import dataclass
import time
from typing import Any, Callable

import httpx

from seo_agents.external_service_clients.keyword_data_apis.provider_env_settings import env_number
from seo_agents.shared.workflow_support.json_file_cache import JsonFileCache
from seo_agents.utils.config import setting_flag, setting_text

RETRY_STATUS = {429, 500, 502, 503, 504}


class ProviderError(RuntimeError):
    """A provider call failed. The message is safe to log (no credentials). `status_code` is the HTTP status when the
    provider answered (None for network errors and unparseable bodies), so callers can tell "no data" (404) from
    quota (429) or bad input (400)."""

    def __init__(self, message, status_code=None):
        super().__init__(message)
        self.status_code = status_code


def keyword_provider_cache_from_env() -> JsonFileCache:
    """The keyword providers' JsonFileCache configured by SEO_KEYWORD_CACHE / _DIR / _TTL_DAYS (see the module docstring)."""
    return JsonFileCache(setting_text('SEO_KEYWORD_CACHE_DIR', empty_means_default=True),
                         env_number('SEO_KEYWORD_CACHE_TTL_DAYS'),
                         setting_flag('SEO_KEYWORD_CACHE'))


@dataclass
class Fetched:
    data: Any
    cached: bool


class HttpTransport:
    """httpx wrapper: JSON in/out, cache, retries with exponential backoff on 429/5xx and network errors."""

    def __init__(self, client: httpx.Client | None = None, cache: JsonFileCache | None = None, *,
                 max_retries: int = 3, backoff: float = 1.0, timeout: float = 60.0,
                 sleep: Callable[[float], None] = time.sleep):
        self.client = client or httpx.Client(timeout=timeout)
        self.cache = cache or JsonFileCache('.cache/keyword_research', enabled=False)
        self.max_retries = max_retries
        self.backoff = backoff
        self.sleep = sleep
        self.calls = 0

    @classmethod
    def from_env(cls, client: httpx.Client | None = None):
        return cls(client, keyword_provider_cache_from_env())

    def fetch(self, method: str, url: str, *, json_body: Any = None, params: dict | None = None,
              headers: dict | None = None, auth: Any = None, cacheable: bool = True,
              data: dict | None = None, parse: str = 'json') -> Fetched:
        key = JsonFileCache.key(method, url, params, json_body if json_body is not None else None)
        if cacheable:
            hit = self.cache.get(key)
            if hit is not None:
                return Fetched(hit, True)
        attempt = 0
        while True:
            attempt += 1
            self.calls += 1
            try:
                response = self.client.request(method, url, json=json_body, params=params, headers=headers,
                                               auth=auth, data=data)
            except httpx.HTTPError as error:
                if attempt <= self.max_retries:
                    self._wait(attempt, None)
                    continue
                raise ProviderError(_safe_url(url) + ': network error ' + type(error).__name__) from None
            if response.status_code in RETRY_STATUS and attempt <= self.max_retries:
                self._wait(attempt, response.headers.get('retry-after'))
                continue
            if response.status_code >= 400:
                raise ProviderError(_safe_url(url) + ': HTTP ' + str(response.status_code) + ' ' + _snippet(response),
                                    status_code=response.status_code)
            try:
                payload = response.json() if parse == 'json' else response.text
            except ValueError:
                raise ProviderError(_safe_url(url) + ': response is not JSON') from None
            if cacheable:
                self.cache.set(key, payload, endpoint=_safe_url(url))
            return Fetched(payload, False)

    def _wait(self, attempt, retry_after):
        delay = self.backoff * (2 ** (attempt - 1))
        if retry_after:
            try:
                delay = max(delay, min(float(retry_after), 60.0))
            except ValueError:
                pass
        self.sleep(delay)


def _safe_url(url):
    return str(url).split('?', 1)[0]


def _snippet(response):
    text = response.text or ''
    return text[:200].replace('\n', ' ')
