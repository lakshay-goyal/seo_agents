"""Google OAuth: exchange a refresh token for an access token (shared by Google Ads and Search Console)."""

from __future__ import annotations

from seo_agents.external_service_clients.keyword_data_apis.cached_http_transport import HttpTransport, ProviderError

GOOGLE_TOKEN_URL = 'https://oauth2.googleapis.com/token'


def refresh_access_token(transport: HttpTransport, client_id, client_secret, refresh_token, provider: str) -> str:
    """Exchange a Google OAuth refresh token for an access token (shared by Google Ads and Search Console)."""
    fetched = transport.fetch('POST', GOOGLE_TOKEN_URL, cacheable=False, data={
        'client_id': client_id, 'client_secret': client_secret,
        'refresh_token': refresh_token, 'grant_type': 'refresh_token'})
    token = (fetched.data or {}).get('access_token')
    if not token:
        raise ProviderError(provider + ': OAuth token refresh returned no access_token')
    return token
