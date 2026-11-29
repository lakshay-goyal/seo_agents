"""Chrome UX Report (CrUX) API client: real-user Web Vitals from opted-in Chrome users.

What CrUX data is (and is not):
- Field data: the 75th percentile (p75) of real page loads over a rolling 28-day window, per device class.
  A fix deployed today shows up gradually over the next 28 days, never immediately.
- Only URLs / origins with enough traffic are reported. No data is answered with HTTP 404 and is a normal outcome.
- Origin-level data aggregates every page of the site. It is shown with scope 'origin' and must never be presented as
  the measurement of one page.

Endpoints (POST, JSON body, key in the X-Goog-Api-Key header so it never appears in URLs or logs):
    records:queryRecord         one 28-day record                  query_record()
    records:queryHistoryRecord  up to 40 weekly 28-day records     query_history()

Quota: 150 queries per minute per Google Cloud project, free. 429/5xx are retried by HttpTransport.
Env: CRUX_API_KEY, else PAGESPEED_API_KEY (one Google Cloud key can enable both APIs).
"""

from __future__ import annotations

from urllib.parse import urlsplit

from seo_agents.external_service_clients.keyword_data_apis.cached_http_transport import HttpTransport, ProviderError
from seo_agents.shared.config.web_vitals_thresholds import (CRUX_LCP_SUBPART_KEYS, CRUX_METRIC_KEYS, classify_metric_value,
                                                            core_web_vitals_assessment)
from seo_agents.shared.workflow_support.json_file_cache import JsonFileCache
from seo_agents.utils.env_config import crux_api_key, pagespeed_api_key

RECORD_ENDPOINT = 'https://chromeuxreport.googleapis.com/v1/records:queryRecord'
HISTORY_ENDPOINT = 'https://chromeuxreport.googleapis.com/v1/records:queryHistoryRecord'
CRUX_FORM_FACTOR = {'mobile': 'PHONE', 'desktop': 'DESKTOP'}
DISTRIBUTION_BIN_NAMES = ('good', 'needs_improvement', 'poor')


def crux_api_key_from_env():
    """CRUX_API_KEY, else PAGESPEED_API_KEY, else None."""
    return crux_api_key() or pagespeed_api_key() or None


def as_number(raw):
    """CrUX p75 values are ints, except CLS which is a string ('0.05'); None / 'NaN' -> None."""
    try:
        number = float(raw)
    except (TypeError, ValueError):
        return None
    return None if number != number else number  # NaN check


def iso_date(date):
    """{'year': 2026, 'month': 10, 'day': 4} -> '2026-10-04'."""
    if not isinstance(date, dict) or not date.get('year'):
        return None
    return f"{date['year']:04d}-{date.get('month', 1):02d}-{date.get('day', 1):02d}"


def collection_period(period):
    period = period if isinstance(period, dict) else {}
    return {'first_date': iso_date(period.get('firstDate')), 'last_date': iso_date(period.get('lastDate'))}


def distribution(histogram):
    """Three CrUX bins (good / needs improvement / poor) -> {'good': 0.81, 'needs_improvement': .., 'poor': ..}."""
    if not isinstance(histogram, list) or len(histogram) != 3:
        return None
    densities = [as_number((row or {}).get('density')) for row in histogram]
    return dict(zip(DISTRIBUTION_BIN_NAMES, densities)) if all(d is not None for d in densities) else None


def normalize_record(record, scope, device):
    """One queryRecord `record` -> our field-data record (see the module docstring). None when it has no metrics."""
    metrics_in = (record or {}).get('metrics') if isinstance(record, dict) else None
    if not isinstance(metrics_in, dict) or not metrics_in:
        return None
    metrics, subparts, fractions = {}, {}, {}
    for name, metric in metrics_in.items():
        metric = metric if isinstance(metric, dict) else {}
        p75 = as_number((metric.get('percentiles') or {}).get('p75'))
        if name in CRUX_METRIC_KEYS and p75 is not None:
            key = CRUX_METRIC_KEYS[name]
            metrics[key] = {'p75': p75, 'category': classify_metric_value(key, p75),
                            'distribution': distribution(metric.get('histogram'))}
        elif name in CRUX_LCP_SUBPART_KEYS and p75 is not None:
            subparts[CRUX_LCP_SUBPART_KEYS[name]] = p75
        elif name in ('largest_contentful_paint_resource_type', 'navigation_types') and isinstance(metric.get('fractions'), dict):
            fractions[name] = {k: as_number(v) for k, v in metric['fractions'].items()}
    if not metrics:
        return None
    key = record.get('key') or {}
    out = {'source': 'CrUX API', 'data_kind': 'field', 'scope': scope, 'device': device,
           'form_factor': CRUX_FORM_FACTOR[device], 'key': key.get('url') or key.get('origin'),
           'collection_period': collection_period(record.get('collectionPeriod')),
           'metrics': metrics,
           'assessment': core_web_vitals_assessment({k: v['p75'] for k, v in metrics.items()})}
    if subparts:
        out['lcp_subparts_p75'] = subparts
    if fractions.get('largest_contentful_paint_resource_type'):
        out['lcp_resource_type'] = fractions['largest_contentful_paint_resource_type']
    if fractions.get('navigation_types'):
        out['navigation_types'] = fractions['navigation_types']
    if 'inp_ms' not in metrics:
        out['notes'] = ['INP has too few interactions in CrUX for this key; the assessment uses LCP and CLS only.']
    return out


def normalize_history(record, scope, device):
    """queryHistoryRecord `record` -> {'periods': [{'last_date', 'lcp_ms', 'inp_ms', 'cls', ...}], ...} (oldest first)."""
    if not isinstance(record, dict) or not isinstance(record.get('metrics'), dict):
        return None
    periods = [collection_period(p) for p in record.get('collectionPeriods') or []]
    rows = [{'first_date': p['first_date'], 'last_date': p['last_date']} for p in periods]
    for name, metric in record['metrics'].items():
        key = CRUX_METRIC_KEYS.get(name)
        series = ((metric or {}).get('percentilesTimeseries') or {}).get('p75s') if isinstance(metric, dict) else None
        if not key or not isinstance(series, list):
            continue
        for row, value in zip(rows, series):
            row[key] = as_number(value)
    if not rows:
        return None
    return {'source': 'CrUX History API', 'data_kind': 'field-history', 'scope': scope, 'device': device,
            'form_factor': CRUX_FORM_FACTOR[device], 'periods': rows,
            'note': 'Each point is a 28-day rolling p75 published weekly; consecutive points overlap by 21 days.'}


def site_origin(url):
    parts = urlsplit(url)
    return f'{parts.scheme}://{parts.netloc}' if parts.scheme and parts.netloc else None


class ChromeUxReportClient:
    """Client: CrUX API + CrUX History API (see the module docstring). `available` is False without a key."""

    name = 'chrome_ux_report'

    def __init__(self, api_key=None, transport=None):
        self.api_key = api_key
        self.transport = transport or HttpTransport(cache=JsonFileCache('.cache/crux', enabled=False), max_retries=2,
                                                    backoff=2.0, timeout=30.0)

    @classmethod
    def from_env(cls, transport=None):
        return cls(crux_api_key_from_env(), transport)

    @property
    def available(self):
        return bool(self.api_key)

    def post(self, endpoint, body):
        """The JSON answer; None when CrUX has no data for the key (HTTP 404). Other failures raise ProviderError."""
        try:
            fetched = self.transport.fetch('POST', endpoint, json_body=body, headers={'X-Goog-Api-Key': self.api_key},
                                           cacheable=False)
        except ProviderError as error:
            if getattr(error, 'status_code', None) == 404:
                return None
            raise
        if not isinstance(fetched.data, dict):
            raise ProviderError(endpoint + ': response is not a JSON object')
        return fetched.data

    def query_record(self, *, url=None, origin=None, device='mobile'):
        """Normalized 28-day record for one URL or origin on one device; None when CrUX has no data."""
        scope, target = ('url', url) if url else ('origin', origin)
        data = self.post(RECORD_ENDPOINT, {scope: target, 'formFactor': CRUX_FORM_FACTOR[device]})
        return normalize_record((data or {}).get('record'), scope, device) if data else None

    def query_history(self, *, url=None, origin=None, device='mobile', periods=25):
        """Weekly trend (oldest first) for one URL or origin; None when CrUX has no data."""
        scope, target = ('url', url) if url else ('origin', origin)
        body = {scope: target, 'formFactor': CRUX_FORM_FACTOR[device], 'collectionPeriodCount': max(1, min(40, periods)),
                'metrics': ['largest_contentful_paint', 'interaction_to_next_paint', 'cumulative_layout_shift']}
        data = self.post(HISTORY_ENDPOINT, body)
        return normalize_history((data or {}).get('record'), scope, device) if data else None

    def field_data_for_url(self, url, device='mobile'):
        """URL-level record, else the origin-level record (scope 'origin', labelled as such), else None."""
        record = self.query_record(url=url, device=device)
        if record is not None:
            return record
        origin = site_origin(url)
        return self.query_record(origin=origin, device=device) if origin else None
