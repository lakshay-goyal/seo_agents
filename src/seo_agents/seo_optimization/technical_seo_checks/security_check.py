"""Check 18 (deterministic): HTTPS, http->https redirect, HSTS, security headers, mixed content and insecure forms.

HTTPS is a (light) ranking signal and a trust signal; the other headers are trust/hygiene only. Site-wide fixes are
`platform_config` site changes; on a local/dev origin the served probes describe a dev server, so they become advice.
"""

from __future__ import annotations

import re
from urllib.parse import urlsplit

from seo_agents.seo_optimization.change_proposals import change_operations
from seo_agents.exploration_report_reader.hosting_config_locations import (REDIRECT_CONFIG_LOCATION_BY_HOSTING,
                                                                     response_header_config_location)
from seo_agents.shared.workflow_support.url_host_names import host_without_www
from seo_agents.seo_optimization.change_proposals.change_operations import platform_change
from seo_agents.seo_optimization.seo_check_framework.base_seo_check import BaseSeoCheck, check_result
from seo_agents.seo_optimization.seo_check_framework.page_context import PageContext
from seo_agents.shared.exploration_contract import exploration_signals

SECURITY_CHECK_NAME = 'security'
HSTS_VALUE = 'Strict-Transport-Security: max-age=31536000; includeSubDomains'
HSTS_MIN_AGE = 15768000  # 6 months
SECURITY_HEADERS = (('x-content-type-options', 'X-Content-Type-Options: nosniff'),
                    ('referrer-policy', 'Referrer-Policy: strict-origin-when-cross-origin'),
                    ('content-security-policy', 'Content-Security-Policy (start with Content-Security-Policy-Report-Only)'))


def served_header(ctx, name):
    """Response header from this page's fetch, else from the site home probe."""
    found = ctx.response_headers().get(name)
    if found:
        return found
    served = ctx.get('site_served') or {}
    probe = served.get('security_headers') if isinstance(served.get('security_headers'), dict) else {}
    found = probe.get(name)
    if found:
        return found
    home = served.get('home_headers') if isinstance(served.get('home_headers'), dict) else {}
    return {str(k).lower(): v for k, v in home.items()}.get(name)


def lowercase_hostname(url):
    """Lowercase hostname (www. kept); '' for non-strings or unparsable URLs."""
    try:
        return (urlsplit(url).hostname or '').lower() if isinstance(url, str) else ''
    except ValueError:
        return ''


def site_or_advice(ctx, local, site_changes, advice, topic, text, change):
    """Site change on a real origin; advice on a local/unknown origin (the probe describes a dev server)."""
    if local:
        advice.append(change_operations.advice(ctx, SECURITY_CHECK_NAME, topic, text + ' (measured on a local/unknown origin: verify on production).',
                                 impact='low', evidence={'origin': ctx.get('origin')}))
    else:
        site_changes.append(change)


def transport_findings(ctx, local, https, advice, site_changes):
    hosting = ctx.get('hosting')
    served = ctx.get('site_served') or {}
    gaps = ctx.exploration_gap_codes(exploration_signals.HTTPS_SECURITY_HEADERS_COLLECTOR)
    if not https:
        site_or_advice(ctx, local, site_changes, advice, 'security.https', 'The site is served over http://; serve it over HTTPS',
                       platform_change('platform.https', ctx.get('origin'), 'Serve every URL over HTTPS with a valid certificate',
                                       where=f'{hosting or "hosting"}: enable HTTPS / a managed certificate for the domain',
                                       hosting=hosting, change_id='chg_https', impact='high',
                                       rationale='HTTPS is a ranking signal; browsers mark http pages "Not secure"'))
        return
    hsts_fact = served.get('hsts') if isinstance(served.get('hsts'), dict) else {}
    home_ok = bool(ctx.response_headers()) or hsts_fact.get('status') == 'measured'  # the home fetch answered
    redirect = served.get('http_to_https') if isinstance(served.get('http_to_https'), dict) else None
    measured = bool(redirect) and redirect.get('status') != 'failed' and \
        (redirect.get('status') == 'measured' or redirect.get('value') is not None)
    if measured and home_ok:
        missing = not redirect.get('value')
        temporary = bool(redirect.get('value')) and redirect.get('permanent') is False
        if missing or temporary:
            site_or_advice(ctx, local, site_changes, advice, 'security.http_to_https',
                           'http:// must redirect permanently (301/308) to https://',
                           platform_change('platform.http_to_https',
                                           {'redirects': bool(redirect.get('value')), 'http_status': redirect.get('http_status')},
                                           'http://<host>/* -> 301/308 -> https://<host>/*',
                                           where=REDIRECT_CONFIG_LOCATION_BY_HOSTING.get(hosting, 'hosting / web server redirect rules (301 or 308)'),
                                           hosting=hosting, change_id='chg_http_to_https', impact='high',
                                           rationale='Without a permanent http->https redirect both versions can be crawled and '
                                                     'signals split between them'))
    hsts = served_header(ctx, 'strict-transport-security') or hsts_fact.get('value')
    hsts_measured = bool(ctx.response_headers()) or (hsts_fact.get('status') == 'measured')
    # The repo-analysis 'no-hsts' gap is only a fallback when no response headers were measured, and never on a local origin.
    gap_only = not hsts_measured and 'no-hsts' in gaps and not ctx.get('origin_is_local')
    if not hsts and (hsts_measured or gap_only):
        site_or_advice(ctx, local, site_changes, advice, 'security.hsts', 'Send a Strict-Transport-Security header',
                       platform_change('platform.hsts', None, HSTS_VALUE, where=response_header_config_location(hosting), hosting=hosting,
                                       change_id='chg_hsts', impact='medium',
                                       rationale='HSTS makes browsers use HTTPS directly (no http hop) and blocks downgrade attacks'))
    elif hsts:
        match = re.search(r'max-age\s*=\s*"?(\d+)', str(hsts), re.I)
        if match and int(match.group(1)) < HSTS_MIN_AGE:
            advice.append(change_operations.advice(ctx, SECURITY_CHECK_NAME, 'security.hsts_max_age', f'HSTS max-age is {match.group(1)}s; use at least 6 months '
                                     f'(15768000), ideally `{HSTS_VALUE.split(": ", 1)[1]}`.', impact='low', evidence={'hsts': hsts}))


def security_header_findings(ctx, local, advice):
    """Advice listing missing security headers (reported once, skipped for local origins or when nothing was measured)."""
    if local:
        return
    probe = (ctx.get('site_served') or {}).get('security_headers')
    if not ctx.response_headers() and not (isinstance(probe, dict) and any(probe.values())):
        return  # nothing measured (the probe stores None for every header when the home fetch failed)
    missing = [label for name, label in SECURITY_HEADERS if not served_header(ctx, name)]
    csp = str(served_header(ctx, 'content-security-policy') or '')
    if not served_header(ctx, 'x-frame-options') and 'frame-ancestors' not in csp.lower():
        missing.append("X-Frame-Options: SAMEORIGIN (or CSP frame-ancestors 'self')")
    if missing and ctx.reports_site_wide_items():  # site-wide headers: reported once
        advice.append(change_operations.advice(ctx, SECURITY_CHECK_NAME, 'security.headers', 'Missing security headers (trust/hygiene, not a ranking factor): '
                                 + '; '.join(missing) + f'. Set them in {response_header_config_location(ctx.get("hosting"))}.', impact='low',
                                 evidence={'missing': missing}))


def mixed_content_findings(ctx, origin_host, advice, changes):
    foreign = []
    for image in ctx.get('images') or []:
        if not isinstance(image, dict):
            continue
        src = image.get('src') if isinstance(image.get('src'), str) else ''
        resolved = image.get('resolved') if isinstance(image.get('resolved'), str) else ''
        insecure = src if src.lower().startswith('http://') else resolved if resolved.lower().startswith('http://') else None
        if not insecure:
            continue
        target = change_operations.target_of(image.get('edit'), attr='src') if src.lower().startswith('http://') else None
        if host_without_www(lowercase_hostname(insecure)) == host_without_www(origin_host) and target:
            changes.append(change_operations.make_change(ctx, SECURITY_CHECK_NAME, 'images.src', src, 'https://' + src[len('http://'):], op='set_attr',
                                           target=target, confidence=0.85, impact='high',
                                           rationale='Mixed content: an http:// image on an https page is blocked or flagged by browsers'))
        else:
            foreign.append(insecure)
    resources = [l.get('href') for l in ctx.get('head_links') or [] if isinstance(l, dict) and isinstance(l.get('href'), str)
                 and l['href'].lower().startswith('http://')
                 and re.search(r'(?i)stylesheet|preload|modulepreload|icon|manifest', str(l.get('rel') or ''))]
    foreign += resources
    if foreign:
        advice.append(change_operations.advice(ctx, SECURITY_CHECK_NAME, 'security.mixed_content', 'Mixed content: resources loaded over http:// on an https '
                                 'page are blocked by browsers. Serve them over https (or self-host them).', impact='high',
                                 evidence={'urls': foreign[:10]}))
    insecure_links = [l for l in ctx.get('links') or [] if isinstance(l, dict) and isinstance(l.get('href'), str)
                      and l['href'].lower().startswith('http://')]
    forms = [l['href'] for l in insecure_links if l.get('kind') == 'action']
    if forms:
        advice.append(change_operations.advice(ctx, SECURITY_CHECK_NAME, 'security.insecure_form', 'A form submits to an http:// URL: data is sent unencrypted and '
                                 'browsers warn users. Use https.', impact='high', evidence={'actions': forms[:5]}))


def check_security(ctx, prior=None, writer=None):
    ctx = PageContext.of(ctx, prior or {})
    changes, advice, site_changes = [], [], []
    origin = ctx.get('origin')
    local = bool(ctx.get('origin_is_local')) or not origin
    https = urlsplit(origin).scheme.lower() == 'https' if isinstance(origin, str) and origin else None
    # Unknown origin: nothing was served/measured. Local dev server over http: http is expected there.
    if origin and not (local and not https):
        transport_findings(ctx, local, https, advice, site_changes)
    security_header_findings(ctx, local, advice)
    if https:
        mixed_content_findings(ctx, lowercase_hostname(origin), advice, changes)
    return check_result(data={'https': https, 'local_origin': local}, changes=changes, advice=advice, site_changes=site_changes)


class SecurityCheck(BaseSeoCheck):
    """Check: HTTPS, permanent http->https redirect, HSTS, security headers, mixed content, insecure forms (deterministic)."""

    name = 'security'
    skill = 'https-security'
    seo_category = 'technical'
    uses_model = False
    depends_on = ()

    def run(self, ctx, prior, writer):
        return check_security(ctx, prior or {}, writer)
