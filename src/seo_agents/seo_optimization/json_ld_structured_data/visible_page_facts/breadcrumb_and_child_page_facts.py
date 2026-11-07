"""BreadcrumbList / CollectionPage facts: ancestor pages that exist (the trail) and direct child pages."""

from __future__ import annotations

from urllib.parse import urlsplit

from seo_agents.seo_optimization.json_ld_structured_data.visible_page_facts.page_text_facts import clean_label, title_head


def _path(url):
    path = urlsplit(url or '/').path or '/'
    return path if path == '/' else path.rstrip('/')


def known_pages(ctx):
    """{path: title} of internal pages that exist (manifest + resolved links), noindex/redirected pages excluded."""
    pages = ctx.get('site_pages') or {}
    out = {}
    for row in ctx.get('site_urls') or []:
        path = _path(row.get('url'))
        info = pages.get(row.get('url')) or pages.get(path) or {}
        if info.get('noindex') or info.get('redirects_to') or (info.get('http_status') or 200) >= 400:
            continue
        out[path] = clean_label(title_head(row.get('title'))) if row.get('title') else None
    return out


def trail(ctx):
    """Breadcrumb ancestors that exist as pages: [(path, name)] from the home page down to (excluding) this page."""
    pages = known_pages(ctx)
    parts = [p for p in _path(ctx.get('url')).split('/') if p]
    out, path = [], ''
    for part in parts[:-1]:
        path += '/' + part
        if path in pages:
            out.append((path, pages[path] or part.replace('-', ' ').replace('_', ' ').title()))
    return out


def children(ctx, *, limit=50):
    """Direct child pages of this (collection) page: [(path, name)]."""
    base = _path(ctx.get('url'))
    prefix = '/' if base == '/' else base + '/'
    rows = [(p, n) for p, n in known_pages(ctx).items()
            if p.startswith(prefix) and p != base and '/' not in p[len(prefix):] and n]
    return sorted(rows)[:limit]
