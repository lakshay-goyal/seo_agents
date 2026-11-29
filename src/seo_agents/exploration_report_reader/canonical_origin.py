"""Works out the canonical (production) origin of the site and tells local / preview hosts apart from production."""

from __future__ import annotations

import re
from urllib.parse import urlsplit


LOOPBACK_RANGE_OR_LOCAL_DOMAIN_HOSTNAME = re.compile(r'(?i)^(?:localhost|127(?:\.\d{1,3}){3}|0\.0\.0\.0|\[?::1\]?|.+\.local|.+\.localhost)$')


def is_local_origin(origin):
    """localhost / 127.x / 0.0.0.0 / ::1 / *.local: served probes describe a dev server, not production."""
    if not isinstance(origin, str) or not origin:
        return False
    try:
        host = urlsplit(origin if '://' in origin else 'http://' + origin).hostname or ''
    except ValueError:
        return False
    return bool(LOOPBACK_RANGE_OR_LOCAL_DOMAIN_HOSTNAME.match(host))


# Platform preview/staging hosts: served probes and URLs there describe a deployment preview, not production.
PREVIEW_HOST = re.compile(r'(?i)\.(?:vercel\.app|netlify\.app|pages\.dev|web\.app|firebaseapp\.com|onrender\.com|herokuapp\.com|'
                          r'github\.io|gitlab\.io|surge\.sh|fly\.dev|railway\.app|azurestaticapps\.net|amplifyapp\.com|ngrok(?:-free)?\.app|'
                          r'ngrok\.io|trycloudflare\.com|loca\.lt)$')


def is_preview_origin(origin):
    """*.vercel.app, *.netlify.app, *.pages.dev, ... (deployment previews / platform subdomains)."""
    if not isinstance(origin, str) or not origin:
        return False
    try:
        host = urlsplit(origin if '://' in origin else 'https://' + origin).hostname or ''
    except ValueError:
        return False
    return bool(PREVIEW_HOST.search(host))


def is_nonproduction_origin(origin):
    return is_local_origin(origin) or is_preview_origin(origin)


def _origin_of(host):
    """'example.com' -> 'https://example.com'; local dev hosts without a scheme ('localhost:5173') get http://."""
    if not isinstance(host, str) or not host.strip():
        return None
    host = host.strip()
    if not host.startswith('http'):
        bare = host.lstrip('/')
        host = ('http://' if is_local_origin(bare) else 'https://') + bare
    try:
        parts = urlsplit(host)
    except ValueError:
        return None
    return f'{parts.scheme}://{parts.netloc}' if parts.netloc else None


def canonical_origin(reports, site, origin, site_url=None):
    """Canonical origin. Precedence: a measured, non-local/non-preview exploration canonical_host (the final origin after any
    apex -> www redirect) > explicit --site-url > other candidates (served/CLI origin) > local dev hosts."""
    measured = []
    host = site.get('canonical_host')
    if isinstance(host, dict):
        host = host.get('origin') or host.get('url') or host.get('value') or host.get('host')
    measured.append(_origin_of(host))
    served_host = (site.get('served') or {}).get('canonical_host') if isinstance(site.get('served'), dict) else None
    if isinstance(served_host, dict):
        measured.append(_origin_of(served_host.get('value') or served_host.get('host')))
    measured = [c for c in measured if c]
    found = next((c for c in measured if not is_nonproduction_origin(c)), None)
    if found:
        return found
    explicit = _origin_of(site_url)
    if explicit:
        return explicit
    candidates = measured + [origin.rstrip('/') if isinstance(origin, str) and origin else None]
    candidates = [c for c in candidates if c]
    return next((c for c in candidates if not is_nonproduction_origin(c)), candidates[0] if candidates else None)
