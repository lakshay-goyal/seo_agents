"""URL helpers of the legacy extractors: origin of a URL, route-pattern test, link destination resolution.

    origin(url)                    (scheme, host, port) of an http(s) URL, else None
    is_route_pattern(url)          the path is a route template ([slug], {id}, *, :param), not a concrete URL
    resolve_destination(raw, ...)  resolved URL, fragment-free destination and kind
                                   (action | internal | external | absolute-unclassified | resource) of an href
"""

from pathlib import PurePosixPath
import re
from urllib.parse import urljoin, urlsplit, urlunsplit


def origin(url):
    """(scheme, host, port) of an http(s) URL (default port filled in), else None."""
    parsed = urlsplit(url)
    if parsed.scheme not in {'http', 'https'} or not parsed.hostname:
        return None
    port = parsed.port or (443 if parsed.scheme == 'https' else 80)
    return parsed.scheme.lower(), parsed.hostname.lower(), port


def is_route_pattern(url):
    """True when the URL path is a route template ([slug], {id}, *, :param), not a concrete URL."""
    return bool(re.search(r'[\[\]{}*]|(?:^|/):[^/]+', urlsplit(url).path))


def resolve_destination(raw, page_url, site_url=None, base_href=None):
    """Resolve an href against the page (and <base href>): resolved_url, fragment-free destination, kind, query,
    fragment. Internal links to file extensions are 'resource'; health is left 'not-checked'."""
    base = urljoin(site_url or '', page_url)
    if base_href:
        base = urljoin(base, base_href)
    resolved = urljoin(base, raw)
    parsed = urlsplit(resolved)
    if parsed.scheme and parsed.scheme not in {'http', 'https'}:
        kind = 'action'
    elif parsed.netloc:
        kind = 'internal' if site_url and origin(resolved) == origin(site_url) else 'external' if site_url else 'absolute-unclassified'
    else:
        kind = 'internal'
    if kind == 'internal' and PurePosixPath(parsed.path).suffix.lower() in {
            '.pdf', '.png', '.jpg', '.jpeg', '.gif', '.svg', '.webp', '.avif', '.zip', '.mp4', '.mp3', '.css', '.js'}:
        kind = 'resource'
    return {'resolved_url': resolved, 'destination': urlunsplit(parsed._replace(fragment='')),
            'kind': kind, 'query': parsed.query, 'fragment': parsed.fragment,
            'health': 'not-checked'}
