"""RuntimeObserver: serial per-concrete-URL HTTP baselines, with an honest coverage ledger (DEPRECATED path).

observe_runtime() fetches each concrete URL once and attaches bundle['runtime'] and coverage, in named steps.
"""

from collections import Counter
from datetime import datetime, timezone
import platform
from urllib.parse import urlsplit

from seo_agents.codebase_exploration.live_site_measurement.http_probe import fetch_baseline
from seo_agents.codebase_exploration.deprecated_llm_category_extractors.initial_response import extract_initial_response, reconcile_initial_responses
from seo_agents.codebase_exploration.deprecated_llm_category_extractors.url_origin_resolution import origin


def validate_runtime_config(site_url, max_pages, timeout):
    if type(max_pages) is not int or max_pages < 0 or not 0 < timeout <= 60:
        raise ValueError('max_pages must be nonnegative; timeout must be in (0, 60] seconds')
    if site_url:
        p = urlsplit(site_url)
        if p.scheme not in {'http', 'https'} or not p.hostname or p.username or p.password:
            raise ValueError('site_url must be an HTTP(S) URL without embedded credentials')
        p.port  # Validate port syntax before spending model work.


def observe_runtime(bundle, *, site_url=None, max_pages=100, timeout=12, fetcher=None):
    """Fetch each concrete URL of the evidence bundle once (serially, within site_url's origin, at most max_pages)
    and attach bundle['runtime'] plus coverage ledgers.

    Steps: one ledger row per concrete URL (fetched or with the reason it was not) -> the runtime section ->
    reconcile the initial responses -> destinations of the response links -> coverage of extraction and performance."""
    validate_runtime_config(site_url, max_pages, timeout)
    ledger, responses, link_occurrences = [], [], []
    fetcher = fetcher or fetch_baseline
    attempts = 0
    for concrete in bundle['concrete_urls']:
        url = concrete['url']
        row = pending_ledger_row(url, site_url)
        ledger.append(row)
        if not site_url or attempts >= max_pages:
            continue
        if not is_in_authorized_origin(url, site_url):
            row.update(status='excluded', reason='No concrete HTTP URL within the explicit authorized origin')
            continue
        attempts += 1
        _fetch_into_ledger_row(concrete, row, fetcher, timeout, site_url, responses, link_occurrences)
    counts = Counter(row['status'] for row in ledger)
    bundle['runtime'] = runtime_section(ledger, responses, link_occurrences, site_url, max_pages, timeout)
    reconcile_initial_responses(bundle, responses, site_url=site_url)
    destinations = response_link_destinations(link_occurrences, {row['url'] for row in bundle['concrete_urls']})
    bundle['runtime']['destinations'] = list(destinations.values())
    bundle['coverage']['initial_response_extraction'] = {
        'attempted_urls': attempts, 'html_responses_parsed': sum('initial_html_summary' in r for r in responses),
        'partial_bodies': sum(bool(r.get('body_truncated')) for r in responses),
        'link_occurrences': len(link_occurrences),
        'new_internal_destinations_not_scheduled': sorted(url for url, row in destinations.items()
            if row['kind'] == 'internal' and not row['in_source_frontier']),
        'note': 'Known source frontier only; response-discovered URLs remain outside this run. Destination health is separate from discovery.'}
    bundle['coverage']['performance'] = {'eligible_concrete_urls': len(ledger), 'attempted': attempts,
        'states': dict(counts), 'pending': counts['pending'], 'unresolved_route_families': len(bundle['unresolved_route_families']),
        'all_known_urls_attempted': bool(ledger) and not counts['pending'],
        'all_known_urls_measured': bool(ledger) and counts['success'] == len(ledger),
        'browser_performance_complete': False}
    return bundle


def pending_ledger_row(url, site_url):
    """The ledger row of one concrete URL before it is fetched (pending: no runtime URL, or the request budget)."""
    return {'url': url, 'profile': 'http-initial-response', 'status': 'pending',
            'reason': 'runtime URL not supplied' if not site_url else 'request budget',
            'observation': 'unmeasured', 'lab_or_field': 'synthetic-http-baseline',
            'runs': 0, 'metrics': None}


def is_in_authorized_origin(url, site_url):
    """An http(s) URL without credentials on the same origin as site_url."""
    parsed = urlsplit(url)
    return not (parsed.scheme not in {'http', 'https'} or not parsed.hostname or parsed.username or parsed.password
                or origin(url) != origin(site_url))


def _fetch_into_ledger_row(concrete, row, fetcher, timeout, site_url, responses, link_occurrences):
    """Fetch one URL; fill its ledger row, append the response (and the links of its initial HTML)."""
    url = concrete['url']
    observed_at = datetime.now(timezone.utc).isoformat()
    try:
        result = fetcher(url, timeout=timeout)
    except (OSError, TimeoutError, ValueError) as error:
        result = {'status': 'timeout' if isinstance(error, TimeoutError) else 'failed', 'error': type(error).__name__}
    row.update(status=result['status'], reason=None,
               observation='initial-response' if result.get('http_status') is not None else 'request-attempt',
               runs=1, observed_at=observed_at,
               response_ref='/runtime/responses/' + str(len(responses)),
               metrics={key: result.get(key) for key in ('request_to_headers_ms', 'request_to_first_body_byte_ms',
                   'bounded_body_read_ms', 'body_bytes_read')})
    response = {'requested_url': url, 'observed_at': observed_at, **result}
    if result.get('initial_html') is not None:
        link_occurrences.extend(extract_initial_response(response, row['response_ref'], site_url=site_url))
    responses.append(response)
    concrete['fetch'] = result['status']


def runtime_section(ledger, responses, link_occurrences, site_url, max_pages, timeout):
    """bundle['runtime']: ledger, responses, link occurrences, run configuration and limitations."""
    return {'ledger': ledger, 'responses': responses,
        'link_occurrences': link_occurrences,
        'configuration': {'site_url': site_url, 'max_pages': max_pages, 'timeout_seconds': timeout,
            'concurrency': 1, 'repeats': 1, 'cache_policy': 'fresh worker, no cookies; Cache-Control: no-cache (origin/CDN cache not controlled)',
            'tool': 'Python stdlib HTTP baseline v1', 'python_version': platform.python_version(),
            'environment': 'user-supplied runtime; build mode and deployment identity unverified'},
        'limitations': ['Single-run baseline; socket/network/TLS time included. A truncated body read is not a full navigation timing.',
            'No JavaScript rendering, device/network emulation, LCP/CLS/FCP/TBT/INP, Lighthouse scores or field data.',
            'No crawl expansion or remote sitemap fetch; this measures the enumerated concrete frontier only.',
            'Redirects stay within the explicit origin. External destinations are not requested.',
            'HTTP evidence is recomputed; it is not reused indefinitely from source checkpoints.']}


def response_link_destinations(link_occurrences, known):
    """Destination URL -> {url, kind, health, occurrence_indices, in_source_frontier} for links found in responses."""
    destinations = {}
    for index, link in enumerate(link_occurrences):
        if link['destination'] is not None:
            entry = destinations.setdefault(link['destination'], {'url': link['destination'], 'kind': link['kind'],
                'health': 'not-checked', 'occurrence_indices': [], 'in_source_frontier': link['destination'] in known})
            entry['occurrence_indices'].append(index)
    return destinations


class RuntimeObserver:
    """Tool: fetch a live baseline response and attach runtime observations to an evidence bundle."""

    name = 'runtime_observation'

    def validate_config(self, site_url, max_pages, timeout):
        return validate_runtime_config(site_url, max_pages, timeout)

    def fetch_baseline(self, url, *, timeout=12, max_body_bytes=512000):
        return fetch_baseline(url, timeout=timeout, max_body_bytes=max_body_bytes)

    def observe(self, bundle, *, site_url=None, max_pages=100, timeout=12, fetcher=None):
        return observe_runtime(bundle, site_url=site_url, max_pages=max_pages, timeout=timeout, fetcher=fetcher)
