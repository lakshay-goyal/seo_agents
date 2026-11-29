"""Host names without the 'www.' prefix, so www.example.com and example.com compare equal.

    host_without_www(host)          lowercased host with a leading 'www.' removed; '' for None / ''
    url_netloc_without_www(url)     the same for urlparse(url).netloc (port and user info are kept)
    url_hostname_without_www(url)   the same for urlsplit(url).hostname (no port; raises ValueError like urlsplit
                                    for an unparsable URL)

Other modules keep their own host readers where the rules differ on purpose (e.g. keyword_text_normalization.
host_without_www_or_none drops user info and port and returns None for an empty host); they still use
host_without_www for the 'www.' step when the result is the same.
"""

from __future__ import annotations

from urllib.parse import urlparse, urlsplit


def host_without_www(host):
    """Lowercased `host` with one leading 'www.' removed; '' when `host` is None or empty."""
    return (host or '').lower().removeprefix('www.')


def url_netloc_without_www(url):
    """host_without_www of the URL's network location (urlparse(url).netloc: port and user info kept)."""
    return host_without_www(urlparse(url or '').netloc)


def url_hostname_without_www(url):
    """host_without_www of the URL's hostname (urlsplit(url).hostname: no port); ValueError for an unparsable URL."""
    return host_without_www(urlsplit(url).hostname)
