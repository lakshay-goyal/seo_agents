"""Served-site HTTP probes on the canonical host: robots.txt, sitemaps, soft 404, trailing slash, headers.

Network IO for the site model (used by the build_serve and attribute stages in `site_model/site_model_stages/`).
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from functools import partial
import hashlib
import re
from urllib.parse import urljoin, urlsplit

from seo_agents.codebase_exploration.live_site_measurement.http_probe import NoRedirect, fetch_baseline
from seo_agents.shared.workflow_support.ordered_rule_chain import first_matching_rule


def _host(url):
    return (urlsplit(url).hostname or '').lower()


def _origin(url):
    parts = urlsplit(url)
    return f'{parts.scheme}://{parts.netloc}'


def fetch_text(url, *, timeout=10, max_bytes=2_000_000, max_redirects=3):
    """Small same-origin text fetch (robots.txt, sitemaps). Never follows a redirect to another origin."""
    from urllib.error import HTTPError, URLError
    from urllib.request import Request, build_opener
    opener = build_opener(NoRedirect())
    chain = []
    for _ in range(max_redirects + 1):
        try:
            response = opener.open(Request(url, headers={'User-Agent': 'seo-agents-probe/1.0'}), timeout=timeout)
        except HTTPError as error:
            response = error
        except (URLError, TimeoutError, OSError, ValueError) as error:
            return {'status': None, 'error': type(error).__name__, 'url': url, 'redirect_chain': chain}
        with response:
            status = response.code
            location = response.headers.get('location')
            if status in {301, 302, 303, 307, 308} and location:
                target = urljoin(url, location)
                chain.append({'url': url, 'http_status': status, 'target': target})
                if _origin(target) != _origin(url):
                    return {'status': status, 'url': url, 'redirect_chain': chain, 'final_url': target, 'out_of_scope': True}
                url = target
                continue
            body = response.read(max_bytes) if hasattr(response, 'read') else b''
            if url.endswith('.gz') or body[:2] == b'\x1f\x8b':
                import gzip
                try:
                    body = gzip.decompress(body)
                except OSError:
                    pass
            return {'status': status, 'url': url, 'final_url': url, 'redirect_chain': chain,
                    'content_type': (response.headers.get('content-type') or '').lower(),
                    'body': body.decode('utf-8', errors='replace')}
    return {'status': None, 'error': 'redirect-limit', 'url': url, 'redirect_chain': chain}


def resolve_canonical_host(base_url, fetch=None, hops=4):
    """Follow apex->www and http->https (cross-origin) redirects from the home page first; served behaviour
    (robots, sitemap, soft 404, headers, trailing slash) is then measured on the final host, not on a host
    that only redirects."""
    fetch = fetch or fetch_baseline
    origin, chain = base_url.rstrip('/'), []
    for _ in range(hops):
        response = fetch(origin + '/', timeout=12)
        chain += [{'url': r.get('url'), 'http_status': r.get('http_status'), 'target': r.get('target') or r.get('location')}
                  for r in response.get('redirect_chain') or []]
        final = response.get('final_url')
        if response.get('status') == 'redirect-out-of-scope' and final and _origin(final) != origin:
            origin = _origin(final)
            continue
        break
    hops_cross = [c for c in chain if c.get('target') and c.get('url') and _host(c['target']) != _host(c['url'])]
    scheme = [c for c in chain if c.get('target') and c.get('url') and urlsplit(c['url']).scheme == 'http'
              and urlsplit(c['target']).scheme == 'https']
    return {'requested': base_url.rstrip('/'), 'final_origin': origin, 'final_host': _host(origin), 'redirect_chain': chain,
            'host_redirect': {'from': _host(hops_cross[0]['url']), 'to': _host(hops_cross[0]['target']),
                              'status': hops_cross[0]['http_status'],
                              'permanent': hops_cross[0]['http_status'] in {301, 308}} if hops_cross else None,
            'scheme_redirect': {'status': scheme[0]['http_status'], 'permanent': scheme[0]['http_status'] in {301, 308}} if scheme else None,
            'method': 'raw@' + _host(base_url)}


def looks_like_html(response):
    body = (response.get('body') or '').lstrip()[:200].lower()
    return 'text/html' in (response.get('content_type') or '') or body.startswith(('<!doctype html', '<html'))


@dataclass(frozen=True)
class ServedFileStateRule:
    """One rule: matches(http status, response, file kind 'robots' | 'sitemap') -> truthy when the file is in `state`."""

    state: str
    matches: Callable[[object, dict, str], object]


SERVED_FILE_STATE_RULES_IN_PRIORITY_ORDER = (
    ServedFileStateRule('error', matches=lambda status, response, kind: status is None),
    ServedFileStateRule('missing', matches=lambda status, response, kind: status in {404, 410}),
    ServedFileStateRule('redirect', matches=lambda status, response, kind: status in {301, 302, 303, 307, 308}),
    ServedFileStateRule('error', matches=lambda status, response, kind: status != 200),
    # catch-all rewrite serves index.html: the file does not exist
    ServedFileStateRule('spa-shell-fallback', matches=lambda status, response, kind: looks_like_html(response)),
    ServedFileStateRule('invalid', matches=lambda status, response, kind: kind == 'sitemap' and not re.search(
        r'<(?:urlset|sitemapindex)\b', response.get('body') or '')),
)


def served_file_state(response, kind):
    """present | missing | spa-shell-fallback | redirect | error | invalid for robots.txt / sitemap.xml
    (SERVED_FILE_STATE_RULES_IN_PRIORITY_ORDER on the HTTP status; no match -> present)."""
    status = response.get('status')
    rule = first_matching_rule(SERVED_FILE_STATE_RULES_IN_PRIORITY_ORDER, status, response, kind)
    return rule.state if rule is not None else 'present'


def live_sitemap_urls(base_url, limit=5000, own_hosts=(), fetch=None):
    """Sitemap URLs from robots.txt `Sitemap:` lines and /sitemap.xml on the canonical host.
    Only same-site sitemaps are fetched (SSRF guard); each sitemap is fetched once."""
    from seo_agents.codebase_exploration.source_code_analysis.source_parsing.safe_xml_parser import safe_xml_fromstring
    fetch = fetch or fetch_text
    canonical = resolve_canonical_host(base_url)['final_origin'] if base_url.startswith('http') else base_url
    allowed = {_host(base_url), _host(canonical)} | {h.lower() for h in own_hosts or ()}
    robots = fetch(canonical + '/robots.txt', timeout=10)
    queue = [canonical + '/sitemap.xml']
    if served_file_state(robots, 'robots') == 'present':
        queue += [m.group(1) for m in re.finditer(r'(?im)^\s*sitemap:\s*(\S+)', robots.get('body') or '')]
    urls, seen = [], set()
    while queue and len(urls) < limit and len(seen) < 50:
        url = queue.pop(0)
        if url in seen or _host(url) not in allowed or urlsplit(url).scheme not in {'http', 'https'}:
            continue
        seen.add(url)
        response = fetch(url, timeout=10, max_bytes=10_000_000)
        if served_file_state(response, 'sitemap') != 'present':
            continue
        try:
            root = safe_xml_fromstring(response['body'].encode())
        except Exception:  # noqa: BLE001 - invalid sitemap is a gap, not a crash
            continue
        index = root.tag.rsplit('}', 1)[-1] == 'sitemapindex'
        for element in root.iter():
            if element.tag.rsplit('}', 1)[-1] == 'loc' and element.text:
                loc = element.text.strip()
                if index:
                    queue.append(loc)
                elif _host(loc) in allowed:
                    urls.append((loc, 'sitemap:live'))
    return urls[:limit]


def probe_site(base_url, sample_paths=(), *, fetch=None, text_fetch=None):
    """Served behaviour measured on the canonical host: host/scheme redirects, robots.txt, sitemap.xml,
    soft 404, trailing slash (on a real non-root route), http->https and security headers.
    Each fact carries {value, method: raw@<host>, status: measured|failed|not-run}.

    The probes run in this order (one request each, two for the trailing slash): home page, robots.txt,
    sitemap.xml, a missing URL, the trailing-slash pair, http://; the header facts are read from the home page."""
    fetch = fetch or fetch_baseline
    text_fetch = text_fetch or fetch_text
    host = resolve_canonical_host(base_url, fetch)
    final = host['final_origin']
    fact = partial(probe_fact, 'raw@' + host['final_host'])
    probes = {'canonical_host': fact(final, host=host['final_host'], requested=host['requested'],
                                     redirect_chain=host['redirect_chain'], host_redirect=host['host_redirect'],
                                     scheme_redirect=host['scheme_redirect'])}
    home = fetch(final + '/', timeout=12)
    probes['home_headers'] = home.get('headers')
    probes['robots_txt'] = _robots_txt_probe(final, text_fetch, fact)
    probes['sitemap_xml'] = _sitemap_xml_probe(final, text_fetch, fact)
    probes['soft_404'] = _soft_404_probe(base_url, final, home, fetch, fact)
    probes['trailing_slash'] = _trailing_slash_probe(final, sample_paths, fetch, fact)
    if final.startswith('https://'):
        probes['http_to_https'] = _http_to_https_probe(final, fetch, fact)
    headers = probes['home_headers'] or {}
    probes['security_headers'] = {name: headers.get(name) for name in ('strict-transport-security', 'content-security-policy', 'x-frame-options',
                                                                       'x-content-type-options', 'referrer-policy', 'permissions-policy')}
    probes['hsts'] = fact(headers.get('strict-transport-security'), 'measured' if home.get('http_status') else 'failed')
    probes['x_robots_tag'] = fact(headers.get('x-robots-tag'), 'measured' if home.get('http_status') else 'failed')
    return probes


def probe_fact(method, value, status='measured', **extra):
    """One probe fact: {value, method, status, **extra}."""
    return {'value': value, 'method': method, 'status': status, **extra}


def _robots_txt_probe(final, text_fetch, fact):
    """robots.txt state (present / missing / spa-shell-fallback / ...), its HTTP status and body (when present)."""
    robots = text_fetch(final + '/robots.txt', timeout=10)
    state = served_file_state(robots, 'robots')
    probe = fact(state, 'measured' if robots.get('status') is not None else 'failed',
                 http_status=robots.get('status'), content_type=robots.get('content_type'),
                 body=(robots.get('body') or '')[:5000] if state == 'present' else None)
    probe['status_code'] = robots.get('status')
    return probe


def _sitemap_xml_probe(final, text_fetch, fact):
    """/sitemap.xml state (present / invalid / missing / ...) and its HTTP status."""
    sitemap = text_fetch(final + '/sitemap.xml', timeout=10)
    return fact(served_file_state(sitemap, 'sitemap'), 'measured' if sitemap.get('status') is not None else 'failed',
                http_status=sitemap.get('status'), content_type=sitemap.get('content_type'))


def _soft_404_probe(base_url, final, home, fetch, fact):
    """A made-up URL answering 200 is a soft 404; the same body as the home page means an SPA catch-all."""
    missing = fetch(final + '/seo-agents-probe-' + hashlib.sha1(base_url.encode()).hexdigest()[:8], timeout=10)
    same_as_home = bool(missing.get('initial_html')) and missing.get('initial_html') == home.get('initial_html')
    soft = missing.get('http_status') == 200
    return fact(soft, 'measured' if missing.get('http_status') else 'failed', http_status=missing.get('http_status'),
                soft_404=soft, same_body_as_home=same_as_home,
                kind=('spa-catch-all' if same_as_home else 'soft-404') if soft else None)


def _trailing_slash_probe(final, sample_paths, fetch, fact):
    """Trailing-slash policy on the first concrete non-root route; not-run when there is none."""
    sample = next((p for p in sample_paths if p and p != '/' and not PLACEHOLDER_SEGMENT.search(p)), None)
    if not sample:
        return fact(None, 'not-run', reason='no concrete non-root route to probe')
    sample = '/' + sample.strip('/')
    slash = fetch(final + sample + '/', timeout=10)
    plain = fetch(final + sample, timeout=10)
    a, b = slash.get('http_status'), plain.get('http_status')
    a_redirect, b_redirect = bool(slash.get('redirect_chain')), bool(plain.get('redirect_chain'))
    policy = ('redirect-to-no-slash' if a_redirect and not b_redirect else 'redirect-to-slash' if b_redirect and not a_redirect
              else 'duplicate (both 200)' if a == 200 and b == 200 else 'inconsistent')
    return fact(policy, sample=sample, with_slash=a, without_slash=b,
                redirect_statuses=[r.get('http_status') for r in (slash.get('redirect_chain') or []) + (plain.get('redirect_chain') or [])],
                redirects=[r.get('location') for r in (slash.get('redirect_chain') or []) + (plain.get('redirect_chain') or [])])


def _http_to_https_probe(final, fetch, fact):
    """Does http:// redirect to https:// (and permanently)?"""
    insecure = fetch('http://' + final[len('https://'):] + '/', timeout=10)
    chain = insecure.get('redirect_chain') or []
    first = chain[0].get('http_status') if chain else None
    return fact(bool(chain) and str(chain[-1].get('target') or '').startswith('https://') or
                str(insecure.get('final_url') or '').startswith('https://'),
                status='failed' if insecure.get('status') in {None, 'failed', 'timeout', 'network-error'} else 'measured',
                http_status=first,
                permanent=first in {301, 308} if first else None, redirect_chain=chain)


PLACEHOLDER_SEGMENT = re.compile(r'[\[\]{}<>*:]')
