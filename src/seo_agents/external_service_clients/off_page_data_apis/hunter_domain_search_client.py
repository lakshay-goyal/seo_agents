"""Hunter Domain Search (optional): publicly sourced professional email addresses of a publisher's domain.

    GET https://api.hunter.io/v2/domain-search?domain=<domain>&limit=<n>     header X-API-KEY: HUNTER_API_KEY

Privacy by default: only role-based ('generic') addresses such as editor@ / press@ are returned. Personal addresses
are returned only when SEO_OFFPAGE_ALLOW_PERSONAL_CONTACTS=1 (the operator then owns the legal basis, e.g. GDPR
legitimate interest, and must honour opt-outs). Each address keeps Hunter's `confidence` and public `sources`.
"""

from __future__ import annotations

import os

from seo_agents.external_service_clients.keyword_data_apis.cached_http_transport import HttpTransport, ProviderError
from seo_agents.external_service_clients.keyword_data_apis.provider_env_settings import provider_env_flag
from seo_agents.shared.precondition_verifiers.environment_verifier import EnvironmentVerifier

HUNTER_DOMAIN_SEARCH_URL = 'https://api.hunter.io/v2/domain-search'


class HunterDomainSearchClient:
    """Tool: domain_contacts(domain) -> [{'email', 'type', 'confidence', 'position', 'department', 'sources'}]."""

    name = 'hunter'

    def __init__(self, transport: HttpTransport, *, api_key=None, allow_personal=False, verifier=None):
        self.transport = transport
        self.api_key = api_key
        self.allow_personal = allow_personal
        self.verifier = verifier or EnvironmentVerifier()

    @classmethod
    def from_env(cls, transport):
        return cls(transport, api_key=os.getenv('HUNTER_API_KEY'),
                   allow_personal=provider_env_flag('SEO_OFFPAGE_ALLOW_PERSONAL_CONTACTS', False))

    @property
    def available(self):
        return bool(self.api_key)

    def domain_contacts(self, domain, *, limit=10):
        self.verifier.require_credentials(self.available, 'hunter', ProviderError)
        params = {'domain': domain, 'limit': min(max(limit, 1), 100)}
        if not self.allow_personal:
            params['type'] = 'generic'
        data = (self.transport.fetch('GET', HUNTER_DOMAIN_SEARCH_URL, params=params,
                                     headers={'X-API-KEY': self.api_key}).data or {}).get('data') or {}
        out = []
        for row in data.get('emails') or []:
            if not isinstance(row, dict) or not row.get('value'):
                continue
            if row.get('type') != 'generic' and not self.allow_personal:
                continue
            out.append({'email': row['value'], 'type': row.get('type'), 'confidence': row.get('confidence'),
                        'position': row.get('position'), 'department': row.get('department'),
                        'sources': [s.get('uri') for s in row.get('sources') or [] if isinstance(s, dict) and s.get('uri')][:5]})
        return out
