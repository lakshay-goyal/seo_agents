"""Status of every page in the site model by path: HTTP status, noindex, redirect target, template, sitemap."""

from __future__ import annotations

import re

from seo_agents.exploration_report_reader import page_field_accessors
from seo_agents.shared.exploration_contract.page_field_record import head_field_value


def _url_without_host_fragment_or_final_slash(url):
    """Drop an http(s) or protocol-relative host and the #fragment, then a final '/' ('/a/?q' keeps its slash)."""
    if not isinstance(url, str) or not url:
        return None
    path = re.sub(r'^(?:https?:)?//[^/]+', '', url.strip()).split('#')[0]
    path = path or '/'
    return path if path == '/' else path.rstrip('/') or '/'


def page_record_has_noindex(page):
    """True when a site-model page record's meta robots or X-Robots-Tag header says noindex/none."""
    robots = page_field_accessors.whitespace_collapsed_text_or_none(head_field_value(page, 'robots')) or ''
    headers = ((page.get('http') or {}).get('headers') or {}) if isinstance(page.get('http'), dict) else {}
    x_robots = headers.get('x-robots-tag') if isinstance(headers, dict) else None
    tokens = set(re.split(r'[\s,;:]+', (robots + ' ' + (x_robots if isinstance(x_robots, str) else '')).lower()))
    return bool(tokens & {'noindex', 'none'})


def page_redirect_target(page):
    http = page.get('http') if isinstance(page.get('http'), dict) else {}
    own = _url_without_host_fragment_or_final_slash(page.get('url'))
    final = _url_without_host_fragment_or_final_slash(http.get('final_url'))
    if final:  # host-only redirects (apex -> www) keep the path: not a page redirect
        return final if own and final.split('?')[0] != own.split('?')[0] else None
    chain = [r for r in (http.get('redirect_chain') or []) if isinstance(r, dict)]
    target = (chain[-1].get('location') or chain[-1].get('target')) if chain else None
    if isinstance(target, str) and target:
        path = _url_without_host_fragment_or_final_slash(target) if target.startswith(('http', '/')) else target
        return path if path and path != own else None
    return None


def site_pages(reports):
    """{path: {http_status, noindex, redirects_to, template}} for every page record in the model."""
    out = {}
    for page in (reports.pages or {}).values():
        if not isinstance(page, dict):
            continue
        url = page.get('url') or page.get('route')
        if not isinstance(url, str):
            continue
        status = (page.get('http') or {}).get('http_status') if isinstance(page.get('http'), dict) else None
        discovered = page.get('discovered_by') if isinstance(page.get('discovered_by'), list) else []
        out[url] = {'http_status': status if isinstance(status, int) else None, 'noindex': page_record_has_noindex(page),
                    'redirects_to': page_redirect_target(page), 'template': page.get('instance_status') == 'template',
                    'kind': page.get('kind') or 'page', 'in_sitemap': 'sitemap:live' in discovered}
    return out
