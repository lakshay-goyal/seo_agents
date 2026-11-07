"""Which hosting platform serves the site (vercel, netlify, cloudflare, firebase, nginx, apache, ...), from exploration facts.

Order of evidence: an explicit `hosting` fact on the site record wins; otherwise HOSTING_RULES_IN_PRIORITY_ORDER is tried
on the home page response headers and then on the repository's config file paths; the first matching rule names
the platform. No match -> None.

    detect_hosting_platform(site, file_paths)   'vercel' | 'netlify' | ... | None
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
import re

from seo_agents.shared.workflow_support.ordered_rule_chain import first_matching_rule

# Response headers joined (lowercased) into one text that the header rules search for the platform name.
SERVER_TEXT_HEADERS = ('server', 'x-vercel-id', 'x-nf-request-id', 'cf-ray')
# (platform, response header only that platform sends, platform name as it appears in the server text)
HOSTING_RESPONSE_HEADER_SIGNS = (('vercel', 'x-vercel-id', 'vercel'), ('netlify', 'x-nf-request-id', 'netlify'),
                                 ('cloudflare', 'cf-ray', 'cloudflare'))
# (platform, repository config file path pattern)
HOSTING_CONFIG_FILE_PATTERNS = (('vercel', re.compile(r'(?:^|/)vercel\.json$')), ('netlify', re.compile(r'(?:^|/)(?:netlify\.toml|_redirects)$')),
                                ('cloudflare', re.compile(r'(?:^|/)(?:wrangler\.toml|_routes\.json)$')), ('firebase', re.compile(r'(?:^|/)firebase\.json$')),
                                ('nginx', re.compile(r'(?:^|/)nginx[^/]*\.conf$|(?:^|/)conf\.d/')), ('apache', re.compile(r'(?:^|/)\.htaccess$')))


@dataclass(frozen=True)
class HostingSignals:
    """What the hosting rules look at: the home page response headers, their joined server text, the repo file paths."""

    headers: dict
    server_text: str
    file_paths: tuple | list

    @classmethod
    def read(cls, site, file_paths):
        headers = ((site.get('served') or {}).get('home_headers') or {})
        server_text = ' '.join(str(headers.get(k) or '') for k in SERVER_TEXT_HEADERS).lower()
        return cls(headers, server_text, file_paths)


@dataclass(frozen=True)
class HostingRule:
    """One rule: matches(signals) -> truthy when the site is hosted on `platform`."""

    platform: str
    matches: Callable[[HostingSignals], object]


def _response_header_rule(platform, header, server_name):
    return HostingRule(platform, matches=lambda s: s.headers.get(header) or server_name in s.server_text)


def _config_file_rule(platform, pattern):
    return HostingRule(platform, matches=lambda s: any(pattern.search(p) for p in s.file_paths))


# Response headers first (they measure the live site), then config files in the repository.
HOSTING_RULES_IN_PRIORITY_ORDER = (
    tuple(_response_header_rule(platform, header, server_name) for platform, header, server_name in HOSTING_RESPONSE_HEADER_SIGNS)
    + tuple(_config_file_rule(platform, pattern) for platform, pattern in HOSTING_CONFIG_FILE_PATTERNS)
)


def explicit_hosting_platform(site):
    """The site record's own `hosting` fact (a string, or a dict with platform/name/value), lowercased; None when absent."""
    explicit = site.get('hosting')
    if isinstance(explicit, dict):
        explicit = explicit.get('platform') or explicit.get('name') or explicit.get('value')
    if isinstance(explicit, str) and explicit:
        return explicit.lower()
    return None


def detect_hosting_platform(site, file_paths=()):
    """Hosting platform from exploration facts (explicit > response headers > config files); None when unknown."""
    explicit = explicit_hosting_platform(site)
    if explicit is not None:
        return explicit
    rule = first_matching_rule(HOSTING_RULES_IN_PRIORITY_ORDER, HostingSignals.read(site, file_paths))
    return rule.platform if rule else None
