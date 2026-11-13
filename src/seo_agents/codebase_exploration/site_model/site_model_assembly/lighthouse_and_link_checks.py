"""Run the site-wide live measurements on the served site: Web Vitals on representative URLs and link checks.

    resolve_field_origin()  the public production origin whose real users CrUX reports on (or None)
    run_lighthouse()   Lighthouse / PSI lab + CrUX field data on one representative URL per template (SEO_LIGHTHOUSE_MAX_PAGES)
    site_field_history()    CrUX History API weekly trend for the production origin
    run_link_checks()  status of every internal link and a sample of external ones (SEO_EXTERNAL_LINK_SAMPLE)
    link_state()       ok | broken | blocked | error for one link-check result (bot walls are blocked, not broken)
    same_site()        same host and port as the served base URL
"""

from __future__ import annotations

import re
from urllib.parse import urljoin, urlsplit

from seo_agents.shared.workflow_support.step_logger import progress
from seo_agents.utils.config import setting_int, setting_text


def same_site(url, base):
    if not url:
        return False
    a, b = urlsplit(url), urlsplit(base)
    return (a.hostname or '').lower() == (b.hostname or '').lower() and (a.port or None) == (b.port or None)


def origin_of(url):
    parts = urlsplit(url if '://' in url else 'https://' + url)
    return f'{parts.scheme}://{parts.netloc}' if parts.netloc else None


PREVIEW_SUFFIXES = ('.vercel.app', '.netlify.app', '.pages.dev', '.github.io', '.web.app', '.onrender.com')
PUBLIC_DOMAIN_NAME = re.compile(r'^(?:[a-z0-9](?:[a-z0-9-]*[a-z0-9])?\.)+[a-z]{2,}$')


def public_domain_name(host):
    """A registrable-looking public domain name: not an IP address (nor www.<IP>), not localhost / *.local."""
    from seo_agents.codebase_exploration.live_site_measurement.lighthouse_audit import public_url
    host = (host or '').lower().strip('.')
    return bool(PUBLIC_DOMAIN_NAME.match(host)) and public_url('https://' + host.removeprefix('www.'))


def resolve_field_origin(base_url, own_hosts=(), *, crux_client=None):
    """(origin, how it was chosen). CrUX only knows public production origins, and https://example.com and
    https://www.example.com are different origins, so declared hosts are tried until CrUX has data for one.
    Order: SEO_WEB_VITALS_FIELD_ORIGIN > the served URL when it is public > hosts declared in the source."""
    from seo_agents.codebase_exploration.live_site_measurement.lighthouse_audit import public_url
    from seo_agents.external_service_clients.keyword_data_apis.cached_http_transport import ProviderError
    from seo_agents.external_service_clients.web_performance_apis.chrome_ux_report_client import ChromeUxReportClient
    explicit = setting_text('SEO_WEB_VITALS_FIELD_ORIGIN')
    if explicit:
        return origin_of(explicit), 'SEO_WEB_VITALS_FIELD_ORIGIN'
    if base_url and public_url(base_url):
        return origin_of(base_url), 'served site URL'
    candidates = [origin_of(host) for host in sorted(own_hosts or (), key=lambda h: (h.endswith(PREVIEW_SUFFIXES), h.startswith('www.'), h))
                  if public_domain_name(host)][:3]
    client = crux_client or ChromeUxReportClient.from_env()
    if not candidates or not client.available:
        return (candidates[0], 'host declared in the source (not verified: no CrUX key)') if candidates else (None, 'no public host known')
    for candidate in candidates:
        try:
            if client.query_record(origin=candidate, device='mobile'):
                return candidate, 'host declared in the source (CrUX has data for it)'
        except ProviderError:
            break
    return candidates[0], 'host declared in the source (CrUX has no data for any declared host)'


def url_path_and_query(url):
    parts = urlsplit(url)
    return (parts.path or '/') + ('?' + parts.query if parts.query else '')


def run_lighthouse(base_url, pages, field_origin=None):
    """{page id: Web Vitals result} for one representative page per template (home first). field_origin + page path is
    the page's public URL for CrUX."""
    from seo_agents.codebase_exploration.live_site_measurement.lighthouse_audit import measure_many, performance_available
    if not performance_available(base_url, field_origin):
        return {}
    limit = setting_int('SEO_LIGHTHOUSE_MAX_PAGES')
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
    # Measure the URL the crawler actually loaded (e.g. /about.html behind the route /about), so Lighthouse sees the
    # same page as the renderer; the route URL only when there is no same-site final URL.
    urls = {page['id']: (final if same_site(final := (page.get('http') or {}).get('final_url'), base_url)
                         else urljoin(base_url + '/', page['url'].lstrip('/'))) for page in chosen}
    # The production URL for CrUX: the measured URL's path (and query) on the production origin.
    field_urls = {url: (urljoin(field_origin + '/', url_path_and_query(url).lstrip('/')) if field_origin else None)
                  for url in urls.values()}
    with progress(f'site model: Web Vitals (lab + field) on {len(chosen)} representative URLs'):
        by_url = measure_many(field_urls)
        return {pid: by_url.get(url) for pid, url in urls.items() if by_url.get(url)}


def site_field_history(field_origin):
    """CrUX History API trend for the origin (SEO_WEB_VITALS_HISTORY=0 turns it off)."""
    from seo_agents.codebase_exploration.live_site_measurement.lighthouse_audit import collect_field_history
    if setting_text('SEO_WEB_VITALS_HISTORY') == '0':
        return {'status': 'skipped', 'reason': 'SEO_WEB_VITALS_HISTORY=0'}
    return collect_field_history(field_origin)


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
        return check_link_urls_over_http(internal, external, external_sample=setting_int('SEO_EXTERNAL_LINK_SAMPLE'))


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
