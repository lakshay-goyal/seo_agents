"""Turn a failed Web Vitals API call into a record a report can show: what failed and whether retrying can help.

    failure_record(error)  {'status': 'failed', 'reason': <reason>, 'error': <safe message>}

Reasons: invalid-request (400: bad or private URL), not-authorized (401/403: key missing, wrong or API not enabled),
quota-exceeded (429 after the transport's retries), service-unavailable (5xx after retries), network-error (timeout /
connection), malformed-response (body was not the JSON we expect).
"""

from __future__ import annotations

from seo_agents.external_service_clients.keyword_data_apis.cached_http_transport import ProviderError
from seo_agents.shared.errors.error_reporting import describe_error

REASON_BY_STATUS = {400: 'invalid-request', 401: 'not-authorized', 403: 'not-authorized', 404: 'no-data', 429: 'quota-exceeded'}


def failure_reason(error):
    """The reason name for one failed call (see the module docstring)."""
    status = getattr(error, 'status_code', None)
    if status is not None:
        return REASON_BY_STATUS.get(status, 'service-unavailable' if status >= 500 else 'invalid-request')
    if isinstance(error, ProviderError):  # no status: HttpTransport network errors say so; anything else is a bad body
        return 'network-error' if 'network error' in str(error) else 'malformed-response'
    if isinstance(error, (ValueError, KeyError, TypeError)):
        return 'malformed-response'
    return 'network-error'


def failure_record(error):
    """{'status': 'failed', 'reason': ..., 'error': ...}; the message never carries the API key (keys go in a header)."""
    return {'status': 'failed', 'reason': failure_reason(error), 'error': describe_error(error, 240)}
