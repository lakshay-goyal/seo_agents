"""Polite, robots-aware HTTP access to public web pages for the off-page stage (publisher pages, link checks).

PublicWebPageClient
    fetch(url, use_cache=True)  GET one HTML page -> FetchedPage (status, final URL, redirect flag, headers, HTML).
                                robots.txt is respected per host (unreachable robots.txt = allowed, as crawlers do),
                                live requests to one host are spaced by SEO_OFFPAGE_HOST_DELAY seconds, the body is
                                size-capped and non-HTML bodies are not kept. Nothing raises: failures are in `error`.
    link_status(url)            HEAD (GET when HEAD is refused) -> {'url', 'status', 'final_url', 'error'}; used to
                                find broken outbound links on publisher pages. robots.txt is respected here too.

Link verification passes use_cache=False: a backlink check must see the page as it is now.

Safety: URLs come from untrusted third-party pages, so requests to private, loopback, link-local or reserved
addresses are refused (literal IPs always; resolved host names and every redirect hop on the real transport). A page
that was NOT checked (fetching off, robots.txt disallow, refused address) has `skipped=True`: callers must treat it as
"unknown", never as "down" or "lost".

robots.txt follows RFC 9309: 2xx = parse the rules, 4xx = no rules (allow-all), 5xx or unreachable = disallow-all
for the rest of the run.

`get(method, url) -> (status, final_url, headers, text)` can be injected (tests never touch the network).

Env:
    SEO_OFFPAGE_FETCH            '0' turns every network fetch off (default on)
    SEO_OFFPAGE_CACHE_DIR        cache directory (default .cache/offpage)
    SEO_OFFPAGE_CACHE_TTL_DAYS   cache lifetime for discovery fetches (default 3)
    SEO_OFFPAGE_HOST_DELAY       seconds between live requests to the same host (default 1.0)
"""

from __future__ import annotations

from dataclasses import dataclass, field
import ipaddress
import socket
import time
from urllib.parse import urlparse
from urllib.robotparser import RobotFileParser

from seo_agents.external_service_clients.keyword_data_apis.provider_env_settings import env_number
from seo_agents.shared.errors.error_reporting import describe_error
from seo_agents.shared.workflow_support.json_file_cache import JsonFileCache
from seo_agents.shared.workflow_support.utc_timestamp import utc_now_iso_with_z_suffix
from seo_agents.utils.config import setting_flag, setting_text

OFF_PAGE_USER_AGENT = 'seo-agents-offpage-research/0.1 (+editorial link research; respects robots.txt)'
OFF_PAGE_ROBOTS_AGENT = 'seo-agents-offpage-research'
DEFAULT_MAX_BYTES = 2_000_000


@dataclass
class FetchedPage:
    url: str
    final_url: str | None = None
    status: int | None = None
    headers: dict = field(default_factory=dict)       # lower-case header names
    html: str | None = None
    fetched_at: str | None = None
    redirected: bool = False
    cached: bool = False
    error: str | None = None
    skipped: bool = False                              # not checked at all (fetch off, robots, refused address)

    @property
    def ok(self):
        return self.error is None and self.status is not None and self.status < 400 and self.html is not None


class RefusedAddress(ValueError):
    """The URL points to a private, loopback, link-local or reserved address (never requested)."""


def is_public_address(address):
    ip = ipaddress.ip_address(address)
    return not (ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved or ip.is_multicast
                or ip.is_unspecified)


def refuse_private_url(url, resolve=False):
    """Raise RefusedAddress for localhost / private / reserved targets. resolve=True also checks DNS answers."""
    host = (urlparse(url).hostname or '').strip('[]').lower()
    if not host or host == 'localhost' or host.endswith('.localhost') or host.endswith('.internal'):
        raise RefusedAddress('refused non-public host ' + repr(host))
    try:
        literal = ipaddress.ip_address(host)
    except ValueError:
        literal = None
    if literal is not None:
        if not is_public_address(host):
            raise RefusedAddress('refused non-public address ' + host)
        return
    if resolve:
        try:
            answers = {info[4][0] for info in socket.getaddrinfo(host, None)}
        except OSError:
            return   # unresolvable: the request itself will fail as a network error
        if any(not is_public_address(a.split('%', 1)[0]) for a in answers):
            raise RefusedAddress('refused host resolving to a non-public address: ' + host)


class PublicWebPageClient:
    """Tool: fetch public HTML pages and check link status politely (robots.txt, per-host delay, size cap)."""

    name = 'public_web'

    def __init__(self, get=None, *, enabled=None, cache=None, timeout=15.0, max_bytes=DEFAULT_MAX_BYTES,
                 host_delay=None, sleep=time.sleep, clock=time.monotonic):
        self.enabled = setting_flag('SEO_OFFPAGE_FETCH') if enabled is None else enabled
        self.cache = cache if cache is not None else JsonFileCache(
            setting_text('SEO_OFFPAGE_CACHE_DIR', empty_means_default=True), env_number('SEO_OFFPAGE_CACHE_TTL_DAYS'), True)
        self.timeout = timeout
        self.max_bytes = max_bytes
        self.host_delay = env_number('SEO_OFFPAGE_HOST_DELAY') if host_delay is None else host_delay
        self._get = get
        self._client = None
        self._robots = {}
        self._last_request = {}
        self.sleep = sleep
        self.clock = clock
        self.requests = 0

    # ---------------------------------------------------------------- transport
    def get(self, method, url):
        if self._get is not None:
            return self._get(method, url)
        import httpx
        if self._client is None:
            # the request hook runs for the first request AND every redirect hop
            self._client = httpx.Client(timeout=self.timeout, follow_redirects=True,
                                        headers={'User-Agent': OFF_PAGE_USER_AGENT,
                                                 'Accept': 'text/html,application/xhtml+xml'},
                                        event_hooks={'request': [lambda request: refuse_private_url(str(request.url), True)]})
        with self._client.stream(method, url) as response:
            chunks, size = [], 0
            if method == 'GET':
                for chunk in response.iter_bytes():
                    chunks.append(chunk)
                    size += len(chunk)
                    if size >= self.max_bytes:
                        break
            body = b''.join(chunks)[:self.max_bytes]
            charset = response.charset_encoding or 'utf-8'
            return response.status_code, str(response.url), dict(response.headers), body.decode(charset, errors='replace')

    def wait_for_host(self, url):
        host = urlparse(url).netloc.lower()
        last = self._last_request.get(host)
        if last is not None and self.host_delay > 0:
            wait = self.host_delay - (self.clock() - last)
            if wait > 0:
                self.sleep(wait)
        self._last_request[host] = self.clock()

    def allowed(self, url):
        """robots.txt check for our user agent (RFC 9309: 4xx = allow-all, 5xx / unreachable = disallow-all)."""
        parts = urlparse(url)
        origin = parts.scheme + '://' + parts.netloc
        if origin not in self._robots:
            parser = RobotFileParser()
            try:
                self.wait_for_host(origin)
                status, _, _, text = self.get('GET', origin + '/robots.txt')
                if status >= 500:
                    parser.parse(['User-agent: *', 'Disallow: /'])
                else:
                    parser.parse(text.splitlines() if status < 400 else [])
            except Exception:  # noqa: BLE001 - robots unreachable: disallow-all for this run (RFC 9309)
                parser.parse(['User-agent: *', 'Disallow: /'])
            self._robots[origin] = parser
        return self._robots[origin].can_fetch(OFF_PAGE_ROBOTS_AGENT, url)

    # ---------------------------------------------------------------- public API
    def fetch(self, url, *, use_cache=True):
        if not isinstance(url, str) or not url.startswith(('http://', 'https://')):
            return FetchedPage(url=str(url), error='not an absolute http(s) URL')
        if not self.enabled:
            return FetchedPage(url=url, error='fetching disabled (SEO_OFFPAGE_FETCH=0)', skipped=True)
        try:
            refuse_private_url(url)
        except RefusedAddress as error:
            return FetchedPage(url=url, error=str(error), skipped=True)
        key = JsonFileCache.key('GET', url)
        if use_cache:
            hit = self.cache.get(key)
            if hit:
                return FetchedPage(**{**hit, 'cached': True})
        try:
            if not self.allowed(url):
                return FetchedPage(url=url, error='disallowed by robots.txt', skipped=True)
            self.wait_for_host(url)
            self.requests += 1
            status, final_url, headers, text = self.get('GET', url)
        except RefusedAddress as error:   # a redirect hop pointed to a non-public address
            return FetchedPage(url=url, error=str(error), skipped=True)
        except Exception as error:  # noqa: BLE001 - one page must not stop the run
            return FetchedPage(url=url, fetched_at=utc_now_iso_with_z_suffix(), error=describe_error(error, 160))
        lowered = {str(k).lower(): v for k, v in (headers or {}).items()}
        page = FetchedPage(url=url, final_url=final_url, status=status, headers=lowered, fetched_at=utc_now_iso_with_z_suffix(),
                           redirected=bool(final_url) and final_url.rstrip('/') != url.rstrip('/'))
        if status >= 400:
            page.error = 'HTTP ' + str(status)
        elif 'html' not in (lowered.get('content-type') or 'text/html').lower():
            page.error = 'not HTML: ' + str(lowered.get('content-type'))[:60]
        else:
            page.html = text
        if use_cache and page.error is None:
            self.cache.set(key, {k: getattr(page, k) for k in ('url', 'final_url', 'status', 'headers', 'html',
                                                                'fetched_at', 'redirected')}, endpoint=url.split('?')[0])
        return page

    def link_status(self, url):
        if not isinstance(url, str) or not url.startswith(('http://', 'https://')):
            return {'url': url, 'status': None, 'final_url': None, 'error': 'not an absolute http(s) URL'}
        if not self.enabled:
            return {'url': url, 'status': None, 'final_url': None, 'error': 'fetching disabled (SEO_OFFPAGE_FETCH=0)'}
        try:
            refuse_private_url(url)
            if not self.allowed(url):
                return {'url': url, 'status': None, 'final_url': None, 'error': 'disallowed by robots.txt'}
            self.wait_for_host(url)
            self.requests += 1
            status, final_url, _, _ = self.get('HEAD', url)
            if status in (403, 405, 501):   # many servers refuse HEAD; ask again with GET before calling it broken
                self.wait_for_host(url)
                status, final_url, _, _ = self.get('GET', url)
        except Exception as error:  # noqa: BLE001 - a failed status check is "unknown", never "broken"
            return {'url': url, 'status': None, 'final_url': None, 'error': describe_error(error, 120)}
        return {'url': url, 'status': status, 'final_url': final_url, 'error': None}
