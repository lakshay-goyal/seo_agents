"""Normalise served and source values so they can be compared (case/whitespace/entities, URL paths, asset paths)."""

from __future__ import annotations

from urllib.parse import urlsplit


def casefolded_unescaped_text_or_empty(value):
    """HTML-unescaped, whitespace-collapsed, casefolded text; None and other falsy values -> ''."""
    import html
    return ' '.join(html.unescape(str(value or '')).split()).casefold()


def urlsplit_path_without_trailing_slash(url):
    """urlsplit() path without trailing slash ('' -> '/'); query and fragment dropped; None stays None."""
    if url is None:
        return None
    parsed = urlsplit(url)
    return (parsed.path or '/').rstrip('/') or '/'


def asset_key(src):
    """Comparable asset path: no origin, query or leading ./"""
    if not src:
        return None
    path = urlsplit(src).path if '://' in src else src.split('?')[0]
    return path.lstrip('./').lstrip('/').casefold()
