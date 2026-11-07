"""Lookups that need the whole ExplorationReports, not just one page record.

keyword plan of a page, site facts merged with the exploration shards, the routes.json row of a page, the media a
writer may use, the internal URLs that exist and the served site origin.
"""

from __future__ import annotations

import hashlib
import re

from seo_agents.exploration_report_reader.page_field_accessors import (IMAGE_EXT, VIDEO_EXT,
                                                                       whitespace_collapsed_text_or_none, images,
                                                                       links_out, page_video_rows)


def _path_without_query_fragment_or_trailing_slash(url):
    """'/about/', 'https://x.com/about' and '/about' compare equal."""
    if not isinstance(url, str) or not url:
        return None
    path = re.sub(r'^https?://[^/]+', '', url.strip()).split('#')[0].split('?')[0]
    return path.rstrip('/') or '/'


def keyword_plan(reports, page_id, page=None):
    """The researched PageKeywordPlan for a page: matched by page_id, then by url. None when there is none."""
    plans = (reports.keyword_map or {}).get('pages') or {}
    plan = plans.get(page_id)
    if not isinstance(plan, dict):
        wanted = _path_without_query_fragment_or_trailing_slash((page or {}).get('url') or (page or {}).get('route'))
        plan = next((p for p in plans.values() if isinstance(p, dict) and wanted and _path_without_query_fragment_or_trailing_slash(p.get('url')) == wanted), None)
    return plan if isinstance(plan, dict) else None


def exploration_site(reports):
    """Site facts merged from the site model and the optional exploration shards (shards win when present)."""
    site = dict(reports.site or {})
    shard = (reports.exploration or {}).get('site') or {}
    if isinstance(shard, dict):
        for key, item in shard.items():
            if item not in (None, {}, []):
                site[key] = item
    return site


def route_record(reports, page):
    """routes.json row for a page (head_scope, render mode, template), if the sharded output exists."""
    routes = (reports.exploration or {}).get('routes')
    rows = routes.get('routes') if isinstance(routes, dict) else routes
    url = page.get('url') or page.get('route')
    # exploration_writer route ids are 'r_' + sha1(url)[:10]; site-model page ids are 'p_...' and never equal them.
    rid = 'r_' + hashlib.sha1(str(url).encode()).hexdigest()[:10] if isinstance(url, str) else None
    wanted = _path_without_query_fragment_or_trailing_slash(url)
    for row in rows or []:
        if isinstance(row, dict) and ((rid and row.get('route_id') == rid) or row.get('url') == url):
            return row
    for row in rows or []:
        if isinstance(row, dict) and wanted and _path_without_query_fragment_or_trailing_slash(row.get('url')) == wanted:
            return row
    return {}


def site_assets(reports, page=None):
    """Media the writer may use (never invented): this page's images and videos first, then public/ image and video
    files from the inventory. `type` is image | video."""
    assets, seen = [], set()
    for image in images(page or {}):
        src = image.get('src')
        if src and src not in seen:
            seen.add(src)
            assets.append({'src': src, 'alt': whitespace_collapsed_text_or_none(image.get('alt')), 'on_page': True,
                           'natural': image.get('natural'), 'type': 'image'})
    for video in page_video_rows(page or {}):
        if video['src'] not in seen:
            seen.add(video['src'])
            assets.append({'src': video['src'], 'alt': whitespace_collapsed_text_or_none(video.get('title') or video.get('alt')), 'on_page': True,
                           'natural': None, 'type': 'video'})
    for entry in reports.repo_context.get('file_inventory') or []:
        path = (entry or {}).get('path') or ''
        if path.startswith('public/') and (IMAGE_EXT.search(path) or VIDEO_EXT.search(path)):
            src = path[len('public'):]
            if src not in seen:
                seen.add(src)
                assets.append({'src': src, 'alt': None, 'on_page': False, 'natural': None,
                               'type': 'video' if VIDEO_EXT.search(path) else 'image'})
    return assets


def site_urls(reports):
    """Internal URLs that exist: manifest pages plus internal link targets that resolved (< 400)."""
    urls = {}
    for row in reports.page_rows():
        urls[row['url']] = {'url': row['url'], 'title': whitespace_collapsed_text_or_none(row.get('title')), 'in_model': True}
    for page in reports.pages.values():
        for link in links_out(page):
            href = link.get('href')
            if link.get('kind') == 'internal' and isinstance(href, str) and href.startswith('/') \
                    and not IMAGE_EXT.search(href) and not href.lower().endswith('.pdf') \
                    and (link.get('status') is None or link.get('status') < 400) and href not in urls:
                urls[href] = {'url': href, 'title': whitespace_collapsed_text_or_none(link.get('anchor')), 'in_model': False}
    return list(urls.values())


def measured_site_origin(reports, override=None):
    """Origin to use for absolute URLs: the override, the first measured final URL's origin, or serve.base_url."""
    if override:
        return override.rstrip('/')
    serve = reports.site.get('serve') or {}
    base = serve.get('base_url')
    for page in reports.pages.values():
        final = ((page.get('http') or {}).get('final_url'))
        if isinstance(final, str) and final.startswith('http'):
            match = re.match(r'(https?://[^/]+)', final)
            if match:
                return match.group(1)
    return base.rstrip('/') if isinstance(base, str) else None
