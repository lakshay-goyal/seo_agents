"""PageSpeed Insights API v5 client: one Lighthouse run on Google's servers for a PUBLIC URL.

Used only when the Lighthouse CLI is not installed. PSI runs a single lab measurement per call, so its numbers are
noisier than the CLI's median of several runs. Its `loadingExperience` (CrUX) block is deliberately ignored: Google
has announced that CrUX data will be removed from this API, and ChromeUxReportClient reads the same data directly.

    run(url, device)  {'lighthouse_result': <Lighthouse JSON>, 'analysis_utc': ...}; raises ProviderError

Failures: 400 = invalid or unreachable URL (PSI cannot fetch localhost / private hosts), 429 = quota (retried by
HttpTransport), 5xx = Lighthouse could not finish on Google's side. Env: PAGESPEED_API_KEY.
"""

from __future__ import annotations


from seo_agents.external_service_clients.keyword_data_apis.cached_http_transport import HttpTransport, ProviderError
from seo_agents.shared.workflow_support.json_file_cache import JsonFileCache
from seo_agents.utils.env_config import pagespeed_api_key

ENDPOINT = 'https://www.googleapis.com/pagespeedonline/v5/runPagespeed'
STRATEGY = {'mobile': 'MOBILE', 'desktop': 'DESKTOP'}
CATEGORIES = ('PERFORMANCE', 'SEO', 'ACCESSIBILITY', 'BEST_PRACTICES')


class PageSpeedInsightsClient:
    """Client: PageSpeed Insights v5 runPagespeed (see the module docstring). `available` is False without a key."""

    name = 'pagespeed_insights'

    def __init__(self, api_key=None, transport=None):
        self.api_key = api_key
        self.transport = transport or HttpTransport(cache=JsonFileCache('.cache/pagespeed', enabled=False), max_retries=2,
                                                    backoff=5.0, timeout=120.0)

    @classmethod
    def from_env(cls, transport=None):
        return cls(pagespeed_api_key() or None, transport)

    @property
    def available(self):
        return bool(self.api_key)

    def run(self, url, device='mobile'):
        """One PSI Lighthouse run. Raises ProviderError for HTTP failures and for an answer without a Lighthouse result."""
        params = [('url', url), ('strategy', STRATEGY[device])] + [('category', c) for c in CATEGORIES]
        fetched = self.transport.fetch('GET', ENDPOINT, params=params, headers={'X-Goog-Api-Key': self.api_key}, cacheable=False)
        payload = fetched.data if isinstance(fetched.data, dict) else {}
        result = payload.get('lighthouseResult')
        if not isinstance(result, dict) or not isinstance(result.get('audits'), dict):
            runtime = (result or {}).get('runtimeError') if isinstance(result, dict) else None
            raise ProviderError(ENDPOINT + ': no Lighthouse result in the response'
                                + (f" ({runtime.get('code')})" if isinstance(runtime, dict) else ''))
        return {'lighthouse_result': result, 'analysis_utc': payload.get('analysisUTCTimestamp')}
