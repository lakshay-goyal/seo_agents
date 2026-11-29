"""Detect where the site is hosted (Vercel, Netlify, Cloudflare, ...) from response headers, else from config files."""

from __future__ import annotations

import re

HOSTING_CONFIG_FILE_PATTERNS = [('vercel', re.compile(r'(?:^|/)vercel\.json$')), ('netlify', re.compile(r'(?:^|/)(?:netlify\.toml|_redirects)$')),
                                ('cloudflare', re.compile(r'(?:^|/)(?:wrangler\.toml|wrangler\.jsonc?)$')), ('firebase', re.compile(r'(?:^|/)firebase\.json$')),
                                ('github-pages', re.compile(r'(?:^|/)CNAME$|\.github/workflows/.*pages')), ('apache', re.compile(r'(?:^|/)\.htaccess$')),
                                ('nginx', re.compile(r'(?:^|/)nginx[^/]*\.conf$|(?:^|/)conf\.d/')), ('amplify', re.compile(r'(?:^|/)amplify\.ya?ml$')),
                                ('render', re.compile(r'(?:^|/)render\.ya?ml$')), ('fly', re.compile(r'(?:^|/)fly\.toml$'))]
HOSTING_HEADERS = [('vercel', re.compile(r'vercel', re.I)), ('netlify', re.compile(r'netlify', re.I)),
                   ('cloudflare', re.compile(r'cloudflare', re.I)), ('github-pages', re.compile(r'github\.com', re.I)),
                   ('cloudfront', re.compile(r'cloudfront|AmazonS3', re.I)), ('nginx', re.compile(r'nginx', re.I))]


def detect_hosting(files, probes=None, deployment_config=None):
    """Hosting is a first-class fact: many fixes (redirect status, soft 404, headers) live there, not in code.
    `deployment_config` is the one the project profile collector found (ExplorationSignals.deployment_config())."""
    config = [{'host': name, 'file': path} for path in sorted(files) for name, pattern in HOSTING_CONFIG_FILE_PATTERNS if pattern.search(path)]
    headers = (probes or {}).get('home_headers') or {}
    served_by = next((name for name, pattern in HOSTING_HEADERS
                      if pattern.search(' '.join(str(headers.get(k) or '') for k in ('server', 'x-cache', 'via')))), None)
    primary = served_by or (config[0]['host'] if config else None)
    return {'value': primary, 'served_by': served_by, 'config_files': config[:10], 'deployment_config': deployment_config,
            'method': 'response headers' if served_by else 'config files' if config else 'none'}
