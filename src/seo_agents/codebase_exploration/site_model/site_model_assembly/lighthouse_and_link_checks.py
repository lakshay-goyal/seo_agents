"""Run the site-wide live measurements on the served site: Lighthouse on representative URLs and link checks.

    run_lighthouse()   Lighthouse / PSI on one representative URL per template (SEO_LIGHTHOUSE_MAX_PAGES)
    run_link_checks()  status of every internal link and a sample of external ones (SEO_EXTERNAL_LINK_SAMPLE)
    link_state()       ok | broken | blocked | error for one link-check result (bot walls are blocked, not broken)
    same_site()        same host and port as the served base URL
"""

from __future__ import annotations

import os
from urllib.parse import urljoin, urlsplit

from seo_agents.shared.workflow_support.step_logger import progress


def same_site(url, base):
    if not url:
        return False
    a, b = urlsplit(url), urlsplit(base)
    return (a.hostname or '').lower() == (b.hostname or '').lower() and (a.port or None) == (b.port or None)


def run_lighthouse(base_url, pages):
    from seo_agents.codebase_exploration.live_site_measurement.lighthouse_audit import measure_many, performance_available
    if not performance_available(base_url):
        return {}
    limit = int(os.getenv('SEO_LIGHTHOUSE_MAX_PAGES', '12'))
    # One representative per template first (home, then each template's first instance).
    chosen, templates = [], set()
    for page in sorted(pages, key=lambda p: (p['url'] != '/', p['url'])):
        if page['instance_status'] == 'template' or page['rendering']['method'] != 'measured':
            continue
        if page['template'] not in templates or len(chosen) < limit // 2:
            chosen.append(page)
            templates.add(page['template'])
        if len(chosen) >= limit:
            break
    urls = {page['id']: urljoin(base_url + '/', page['url'].lstrip('/')) for page in chosen}
    with progress(f'site model: lighthouse on {len(chosen)} representative URLs'):
        by_url = measure_many(list(urls.values()))
        return {pid: by_url.get(url) for pid, url in urls.items() if by_url.get(url)}


def run_link_checks(base_url, pages, measured):
    from seo_agents.codebase_exploration.live_site_measurement.link_checker import check_link_urls_over_http
    internal, external = set(), set()
    for page in pages:
        for link in page['links']['out']:
            resolved = link.get('resolved') or (urljoin(base_url + page['url'], link['href']) if link.get('href') else None)
            if not resolved:
                continue
            link['resolved'] = resolved
            (internal if same_site(resolved, base_url) else external).add(resolved)
    with progress(f'site model: link checks ({len(internal)} internal, sample of {len(external)} external)'):
        return check_link_urls_over_http(internal, external, external_sample=int(os.getenv('SEO_EXTERNAL_LINK_SAMPLE', '50')))


def link_state(result):
    """ok | broken | blocked | error. Bot walls (LinkedIn 999, 401/403/429) are blocked, never broken."""
    if result.get('state'):
        return result['state']
    status = result.get('status') or 0
    if status in {401, 403, 429, 999}:
        return 'blocked'
    if status in {404, 410} or status >= 500:
        return 'broken'
    return 'ok' if status else 'error'
