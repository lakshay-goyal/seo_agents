"""Stdlib HTTP baseline worker; one URL per request, no browser, cookies or inherited secrets.

    probe()                   one URL: status, headers, redirect chain (same host only), timing, bounded HTML body
    fetch_baseline()          probe() run in an isolated worker process (http_probe_worker_pool.py)
    answer_probe_requests()   the worker's loop when this file runs as `python -I http_probe.py`: one JSON request
                              line in, one JSON result line out, until stdin closes or stays idle
"""

import json
import os
import select
import sys
import time
from urllib.error import HTTPError, URLError
from urllib.parse import urljoin, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def scheme_host_and_port(url):
    """(scheme, hostname, port) of a URL; the port defaults to 443 for https, else 80."""
    p = urlsplit(url)
    return p.scheme, p.hostname, p.port or (443 if p.scheme == 'https' else 80)


def probe(config):
    url, requested = config['url'], config['url']
    opener = build_opener(NoRedirect())
    redirects = []
    begun = time.perf_counter()
    for _ in range(6):
        request = Request(url, headers={'User-Agent': 'seo-agents-http-baseline/1.0',
                                       'Cache-Control': 'no-cache', 'Accept': 'text/html'})
        try:
            response = opener.open(request, timeout=config['timeout'])
        except HTTPError as error:
            response = error
        except (URLError, TimeoutError, OSError) as error:
            return {'status': 'timeout' if isinstance(error, TimeoutError) or isinstance(getattr(error, 'reason', None), TimeoutError)
                    else 'network-error', 'error': type(error).__name__, 'redirect_chain': redirects}
        with response:
            status = response.code
            headers = {key.lower(): value for key, value in response.headers.items()
                       if key.lower() in {'content-type', 'content-language', 'x-robots-tag', 'cache-control', 'location',
                                           'strict-transport-security', 'content-security-policy', 'x-frame-options',
                                           'x-content-type-options', 'referrer-policy', 'permissions-policy', 'link',
                                           'vary', 'content-encoding', 'server', 'age', 'x-cache', 'etag', 'last-modified'}}
            if status in {301, 302, 303, 307, 308}:
                location = headers.get('location')
                if not location:
                    return {'status': 'redirect-without-location', 'http_status': status, 'redirect_chain': redirects}
                target = urljoin(url, location)
                redirects.append({'url': url, 'http_status': status, 'location': location, 'target': target})
                if scheme_host_and_port(target) != scheme_host_and_port(requested):
                    return {'status': 'redirect-out-of-scope', 'http_status': status, 'redirect_chain': redirects, 'final_url': target}
                url = target
                continue
            header_time = (time.perf_counter() - begun) * 1000
            first_byte = response.read(1)
            first_byte_time = (time.perf_counter() - begun) * 1000 if first_byte else None
            rest = response.read(config['max_body_bytes'])
            body = first_byte + rest
            truncated = len(body) > config['max_body_bytes']
            body = body[:config['max_body_bytes']]
            content_type = headers.get('content-type', '')
            outcome = ('access-blocked' if status in {401, 403, 429} else 'http-error' if status >= 400
                       else 'non-html' if 'text/html' not in content_type and 'application/xhtml+xml' not in content_type
                       else 'success')
            return {'status': outcome, 'http_status': status, 'final_url': url,
                    'redirect_chain': redirects, 'headers': headers,
                    'request_to_headers_ms': round(header_time, 3),
                    'request_to_first_body_byte_ms': round(first_byte_time, 3) if first_byte_time is not None else None,
                    'bounded_body_read_ms': round((time.perf_counter() - begun) * 1000, 3),
                    'body_bytes_read': len(body), 'body_truncated': truncated,
                    'initial_html': body.decode('utf-8', errors='replace') if 'html' in content_type else None,
                    'encoding_note': 'UTF-8 with replacement; declared encodings are not interpreted'}
    return {'status': 'redirect-limit', 'redirect_chain': redirects}


class HttpProbe:
    """Tool: isolated stdlib HTTP probe (runs as its own `python -I` worker; no redirects followed)."""

    name = 'http_probe'

    def probe(self, config):
        return probe(config)


def fetch_baseline(url, *, timeout=12, max_body_bytes=512_000):
    """probe() for one URL in an isolated `python -I` worker (empty environment; see http_probe_worker_pool.py),
    within a wall-time budget of timeout + 1 seconds; returns its JSON result."""
    from seo_agents.codebase_exploration.live_site_measurement.http_probe_worker_pool import PROCESS_HTTP_PROBE_WORKER_POOL
    return PROCESS_HTTP_PROBE_WORKER_POOL.probe({'url': url, 'timeout': timeout, 'max_body_bytes': max_body_bytes},
                                                wall_time_seconds=timeout + 1)


def answer_probe_requests(requests, results, idle_exit_seconds):
    """Worker loop: probe each JSON request line and write its JSON result line; return when `requests` closes or
    no request arrives for idle_exit_seconds. A result that cannot be serialised ends the worker (the pool then
    reports 'HTTP worker failed')."""
    while True:
        if os.name == 'posix' and not select.select([requests], [], [], idle_exit_seconds)[0]:
            return
        line = requests.readline()
        if not line:
            return
        try:
            result = probe(json.loads(line))
        except Exception as error:
            result = {'status': 'failed', 'error': type(error).__name__}
        results.write(json.dumps(result, ensure_ascii=False, allow_nan=False) + '\n')
        results.flush()


if __name__ == '__main__':   # python -I -B http_probe.py <idle exit seconds>
    answer_probe_requests(sys.stdin, sys.stdout, idle_exit_seconds=float(sys.argv[1]))
