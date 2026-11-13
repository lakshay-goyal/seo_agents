"""Web Vitals per URL: lab data (Lighthouse CLI, else PageSpeed Insights) plus real-user field data (CrUX API).

Lab data (one synthetic page load on an emulated device, repeated N times):
1. `lighthouse` CLI on PATH (or `npx lighthouse@13|12` by Node version when SEO_LIGHTHOUSE=npx): mobile + desktop, SEO_LIGHTHOUSE_RUNS
   runs each (default 3). Every metric is the MEDIAN of the successful runs; `metric_runs` keeps each run's value so
   later comparisons can tell a real change from run-to-run noise.
2. PAGESPEED_API_KEY set and the URL is public: one PageSpeed Insights run per device (noisier: a single run).
3. otherwise lab is `unavailable` with the reason - never a fabricated number.

Field data (what real Chrome users experienced, p75 over 28 days) comes from the CrUX API for the PUBLIC production
URL of the page (`field_url`), because a site served inside the sandbox (localhost) has no real users. URL-level data
is preferred; origin-level data is used only as a labelled fallback (scope 'origin').

    measure_performance(url, field_url=None)  {'mobile': lab, 'desktop': lab, 'field_data': {...}, 'status': ...}
    measure_many(urls_to_field_urls)           {url: result}
    collect_field_history(origin)              CrUX History API weekly p75 trend for the origin (both devices)
"""

from __future__ import annotations

import json
import os
import shutil
import statistics
import subprocess
import tempfile
from urllib.parse import urlsplit

from seo_agents.codebase_exploration.live_site_measurement.lighthouse_report_parsing import parse_report
from seo_agents.external_service_clients.keyword_data_apis.cached_http_transport import ProviderError
from seo_agents.external_service_clients.web_performance_apis.chrome_ux_report_client import ChromeUxReportClient
from seo_agents.external_service_clients.web_performance_apis.pagespeed_insights_client import PageSpeedInsightsClient
from seo_agents.external_service_clients.web_performance_apis.provider_failure_classification import failure_record
from seo_agents.shared.errors.error_reporting import describe_error
from seo_agents.utils.config import setting_int, setting_text
from seo_agents.utils.env_config import pagespeed_api_key

DEVICES = ('mobile', 'desktop')


def lighthouse_npx_package():
    """lighthouse@13 on Node >= 22.19 (its minimum), else lighthouse@12; the parser reads both report formats."""
    try:
        version = subprocess.run(['node', '--version'], capture_output=True, text=True, timeout=10, check=True).stdout
        major, minor = (int(part) for part in version.strip().lstrip('v').split('.')[:2])
    except (subprocess.SubprocessError, OSError, ValueError):
        return 'lighthouse@12'
    return 'lighthouse@13' if (major, minor) >= (22, 19) else 'lighthouse@12'


def lighthouse_command():
    mode = setting_text('SEO_LIGHTHOUSE')
    if mode == '0':
        return None
    if shutil.which('lighthouse'):
        return ['lighthouse']
    if mode == 'npx' and shutil.which('npx'):
        return ['npx', '--yes', lighthouse_npx_package()]
    return None


def chrome_flags():
    flags = '--headless=new --disable-dev-shm-usage'
    if hasattr(os, 'geteuid') and os.geteuid() == 0:
        flags += ' --no-sandbox'  # only needed when Chromium runs as root (sandbox container)
    return '--chrome-flags=' + flags


def median_lab_result(results, errors):
    """One lab record from several parsed runs: every metric is the median across runs; diagnostics (LCP element,
    breakdowns, opportunities) come from the run whose LCP is closest to the median LCP."""
    metric_runs = {}
    for result in results:
        for key, value in result['metrics'].items():
            metric_runs.setdefault(key, []).append(value)
    medians = {key: round(statistics.median(values), 4 if key == 'cls' else 1) for key, values in metric_runs.items()}
    median_lcp = medians.get('lcp_ms') or 0
    chosen = dict(min(results, key=lambda r: abs((r['metrics'].get('lcp_ms') or 0) - median_lcp)))
    chosen.update(metrics=medians, metric_runs=metric_runs, lcp_ms_runs=metric_runs.get('lcp_ms', []), runs=len(results),
                  failed_runs=len(errors), status='success' if not errors else 'partial', data_kind='lab')
    if errors:
        chosen['errors'] = errors[-3:]
    return chosen


def lighthouse_failure_text(error):
    """The most useful line Lighthouse wrote to stderr ('Runtime error ...', 'LighthouseError ...'), else the exit code."""
    stderr = error.stderr.decode('utf-8', 'replace') if isinstance(error.stderr, bytes) else str(error.stderr or '')
    lines = [line.strip() for line in stderr.splitlines() if line.strip()]
    useful = next((line for line in reversed(lines) if 'error' in line.lower()), lines[-1] if lines else '')
    return f'lighthouse exited with {error.returncode}: {useful[-300:]}' if useful else f'lighthouse exited with {error.returncode}'


def run_cli(url, form_factor, runs, timeout):
    """`runs` Lighthouse runs; a failed run never discards the successful ones.
    status: success (all runs), partial (some), failed (none, with the last error)."""
    command = lighthouse_command()
    results, errors = [], []
    for _ in range(runs):
        with tempfile.NamedTemporaryFile(suffix='.json') as output:
            args = command + [url, '--output=json', '--output-path=' + output.name, '--quiet',
                              '--only-categories=performance,seo,accessibility,best-practices', chrome_flags()]
            if form_factor == 'desktop':
                args.append('--preset=desktop')
            try:
                subprocess.run(args, capture_output=True, timeout=timeout, check=True)
                with open(output.name, encoding='utf-8') as stream:
                    report = json.load(stream)
                results.append(parse_report(report))
            except subprocess.CalledProcessError as error:  # Lighthouse explains itself on stderr (e.g. status code 404)
                errors.append(lighthouse_failure_text(error))
            except (subprocess.SubprocessError, OSError, ValueError, AttributeError, KeyError, TypeError) as error:
                errors.append(describe_error(error, 200))  # incl. a report the parser cannot read
    if not results:
        return {'status': 'failed', 'error': errors[-1] if errors else 'no runs', 'runs': 0, 'failed_runs': len(errors),
                'metrics': {}}
    result = median_lab_result(results, errors)
    result['method'] = f'lab: lighthouse CLI, median of {len(results)} successful runs (simulated throttling)'
    return result


def run_psi(url, device, client=None):
    """One PageSpeed Insights lab run; failures become {'status': 'failed', 'reason': ...}."""
    client = client or PageSpeedInsightsClient.from_env()
    try:
        answer = client.run(url, device)
    except (ProviderError, ValueError, KeyError, TypeError) as error:
        return failure_record(error)
    try:
        result = parse_report(answer['lighthouse_result'])
    except (AttributeError, KeyError, TypeError, ValueError) as error:
        return failure_record(error)
    result.update(status='success', runs=1, failed_runs=0, data_kind='lab', metric_runs={k: [v] for k, v in result['metrics'].items()},
                  method='lab: PageSpeed Insights, single run on Google servers (noisier than a median of several runs)')
    return result


def collect_field_data(field_url, client=None):
    """{'mobile': record|None, 'desktop': record|None, 'status', 'reason'?} from the CrUX API for one public URL."""
    client = client or ChromeUxReportClient.from_env()
    if not client.available:
        return {'status': 'unavailable', 'reason': 'CRUX_API_KEY (or PAGESPEED_API_KEY) not set'}
    if not field_url:
        return {'status': 'unavailable', 'reason': 'no public production URL for this page (set SEO_WEB_VITALS_FIELD_ORIGIN)'}
    out, failures = {'url': field_url}, {}
    for device in DEVICES:  # one device failing (e.g. 429) must not discard the other's data
        try:
            out[device] = client.field_data_for_url(field_url, device)
        except (ProviderError, ValueError, KeyError, TypeError) as error:
            failures[device] = failure_record(error)
    has_data = any(out.get(device) for device in DEVICES)
    if failures:
        return {**out, 'status': 'partial' if has_data else 'failed', 'failures': failures,
                **({} if has_data else {k: v for k, v in next(iter(failures.values())).items() if k != 'status'})}
    out['status'] = 'success' if has_data else 'no-data'
    if not has_data:
        out['reason'] = 'CrUX has too few real-user samples for this URL and its origin (common for small or new sites)'
    return out


def collect_field_history(origin, *, periods=25, client=None):
    """CrUX History API p75 trend for the ORIGIN on both devices; {'status': ...} when unavailable."""
    client = client or ChromeUxReportClient.from_env()
    if not client.available or not origin:
        return {'status': 'unavailable', 'reason': 'needs CRUX_API_KEY and a public production origin'}
    out = {'origin': origin}
    try:
        for device in DEVICES:
            out[device] = client.query_history(origin=origin, device=device, periods=periods)
    except (ProviderError, ValueError, KeyError, TypeError) as error:
        return {**out, **failure_record(error)}
    out['status'] = 'success' if any(out.get(d) for d in DEVICES) else 'no-data'
    return out


def public_url(url):
    host = (urlsplit(url or '').hostname or '').lower()
    return bool(host) and host not in {'localhost', '127.0.0.1', '0.0.0.0', '::1'} and not host.endswith('.local') \
        and not host.endswith('.localhost')


def measure_lab(url, runs, timeout, psi_client=None):
    """{'mobile': lab, 'desktop': lab} or {'status': 'unavailable', 'reason': ...}."""
    if lighthouse_command():
        return {device: run_cli(url, device, runs, timeout) for device in DEVICES}
    psi_client = psi_client or PageSpeedInsightsClient.from_env()
    if psi_client.available and public_url(url):
        return {device: run_psi(url, device, psi_client) for device in DEVICES}
    reason = ('Lighthouse CLI not installed (npm i -g lighthouse) and PAGESPEED_API_KEY not set' if not psi_client.available
              else 'PageSpeed Insights needs a public URL; Lighthouse CLI not installed')
    return {'status': 'unavailable', 'reason': reason}


def measure_performance(url, *, field_url=None, runs=None, timeout=180, crux_client=None, psi_client=None):
    """Lab (both devices) + field data for one URL. `field_url` is the page's public production URL (defaults to `url`
    when that is public). Each part carries its own status; `status` summarizes the lab part."""
    runs = runs or setting_int('SEO_LIGHTHOUSE_RUNS')
    result = measure_lab(url, runs, timeout, psi_client)
    field_url = field_url or (url if public_url(url) else None)
    result['field_data'] = collect_field_data(field_url, crux_client)  # kept even when unavailable: the reason is the finding
    result['measured_url'] = url
    result['status'] = overall_status(result)
    return result


def overall_status(result):
    """One status for a {mobile, desktop} result so ledgers never say "measured" for a failed run."""
    if not isinstance(result, dict):
        return 'failed'
    if 'mobile' not in result and 'desktop' not in result:
        if (result.get('field_data') or {}).get('status') == 'success':
            return 'field-only'
        return result.get('status') or 'failed'
    states = {(result.get(k) or {}).get('status') for k in DEVICES}
    if states == {'success'}:
        return 'success'
    if 'success' in states or 'partial' in states:
        return 'partial'
    return 'failed'


def measure_many(urls, *, runs=None, timeout=180, concurrency=None):
    """{url: result} for several URLs with a small pool (SEO_LIGHTHOUSE_CONCURRENCY, default 2). `urls` is a list of
    URLs or a {url: field_url} mapping. Each result carries `status` (success | partial | failed | unavailable |
    field-only)."""
    from concurrent.futures import ThreadPoolExecutor
    concurrency = max(1, concurrency or setting_int('SEO_LIGHTHOUSE_CONCURRENCY'))
    field_urls = dict(urls) if isinstance(urls, dict) else {url: None for url in dict.fromkeys(urls)}

    def one(url):
        result = measure_performance(url, field_url=field_urls[url], runs=runs, timeout=timeout)
        result.setdefault('status', overall_status(result))
        return url, result
    with ThreadPoolExecutor(max_workers=concurrency) as pool:
        return dict(pool.map(one, field_urls))


def performance_available(url, field_origin=None):
    """True when any source can measure: the Lighthouse CLI, PSI for a public URL, or CrUX for a public origin."""
    if lighthouse_command():
        return True
    public = public_url(url)
    if pagespeed_api_key() and public:
        return True
    return ChromeUxReportClient.from_env().available and bool(public or field_origin)


class LighthouseAuditor:
    """Tool: Lighthouse CLI (median of N runs) or PageSpeed Insights for lab data, CrUX API for field data."""

    name = 'lighthouse_audit'

    def available(self, url, field_origin=None):
        return performance_available(url, field_origin)

    def measure(self, url, *, field_url=None, runs=None, timeout=180):
        return measure_performance(url, field_url=field_url, runs=runs, timeout=timeout)

    def measure_many(self, urls, *, runs=None, timeout=180, concurrency=None):
        return measure_many(urls, runs=runs, timeout=timeout, concurrency=concurrency)
