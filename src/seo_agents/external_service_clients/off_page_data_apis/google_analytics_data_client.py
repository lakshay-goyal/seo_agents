"""Google Analytics 4 Data API (optional): first-party referral sessions and key events per source domain.

    POST https://analyticsdata.googleapis.com/v1beta/properties/{GA4_PROPERTY_ID}:runReport
    scope https://www.googleapis.com/auth/analytics.readonly

Env: GA4_PROPERTY_ID plus OAuth GA4_CLIENT_ID / GA4_CLIENT_SECRET / GA4_REFRESH_TOKEN. When the GA4_* OAuth values are
unset the GSC_* ones are tried (one Google OAuth client can hold both scopes).

Only the 'Referral' default channel group is read; a source that is absent from the rows is UNKNOWN for that
window (sampling, consent mode and thresholds can hide small numbers), never "zero visits".
"""

from __future__ import annotations


from seo_agents.external_service_clients.keyword_data_apis.cached_http_transport import HttpTransport, ProviderError
from seo_agents.external_service_clients.keyword_data_apis.google_oauth_token_refresher import refresh_access_token
from seo_agents.shared.precondition_verifiers.environment_verifier import EnvironmentVerifier
from seo_agents.utils.env_config import (ga4_client_id, ga4_client_secret, ga4_property_id, ga4_refresh_token, gsc_client_id,
                                         gsc_client_secret, gsc_refresh_token)

GA4_DATA_API_BASE_URL = 'https://analyticsdata.googleapis.com/v1beta/properties/'


class GoogleAnalyticsDataClient:
    """Tool: referral_sessions(start, end) -> [{'source', 'landing_page', 'sessions', 'engaged_sessions', 'key_events'}]."""

    name = 'ga4'

    def __init__(self, transport: HttpTransport, *, property_id=None, client_id=None, client_secret=None,
                 refresh_token=None, verifier=None):
        self.transport = transport
        self.property_id = property_id
        self.client_id, self.client_secret, self.refresh_token = client_id, client_secret, refresh_token
        self.verifier = verifier or EnvironmentVerifier()
        self._access_token = None

    @classmethod
    def from_env(cls, transport):
        return cls(transport, property_id=ga4_property_id(),
                   client_id=ga4_client_id() or gsc_client_id(),
                   client_secret=ga4_client_secret() or gsc_client_secret(),
                   refresh_token=ga4_refresh_token() or gsc_refresh_token())

    @property
    def available(self):
        return all([self.property_id, self.client_id, self.client_secret, self.refresh_token])

    def _token(self):
        if not self._access_token:
            self._access_token = refresh_access_token(self.transport, self.client_id, self.client_secret,
                                                      self.refresh_token, 'ga4')
        return self._access_token

    def referral_sessions(self, start_date, end_date, *, limit=1000):
        self.verifier.require_credentials(self.available, 'ga4', ProviderError)
        body = {'dateRanges': [{'startDate': start_date, 'endDate': end_date}],
                'dimensions': [{'name': 'sessionSource'}, {'name': 'landingPage'}],
                'metrics': [{'name': 'sessions'}, {'name': 'engagedSessions'}, {'name': 'keyEvents'}],
                'dimensionFilter': {'filter': {'fieldName': 'sessionDefaultChannelGroup',
                                               'stringFilter': {'matchType': 'EXACT', 'value': 'Referral'}}},
                'limit': limit}
        data = self.transport.fetch('POST', GA4_DATA_API_BASE_URL + str(self.property_id) + ':runReport',
                                    json_body=body, headers={'Authorization': 'Bearer ' + self._token()}).data or {}
        rows = []
        for row in data.get('rows') or []:
            dims = [d.get('value') for d in row.get('dimensionValues') or []]
            metrics = [m.get('value') for m in row.get('metricValues') or []]
            if len(dims) < 2 or len(metrics) < 3:
                continue
            rows.append({'source': (dims[0] or '').lower(), 'landing_page': dims[1], 'sessions': to_number(metrics[0]),
                         'engaged_sessions': to_number(metrics[1]), 'key_events': to_number(metrics[2])})
        return rows


def to_number(value):
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return int(number) if number.is_integer() else number
