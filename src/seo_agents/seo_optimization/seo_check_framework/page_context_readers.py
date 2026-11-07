"""Small readers over one page's context (ctx) that several checks share: headers, site items, URLs, numbers.
(The www-less host comparison the checks use is shared/workflow_support/url_host_names.host_without_www.)

    page_headers(ctx)      response headers with lowercased names
    owns_site_items(ctx)   does this page report the site-wide items (once per run)?
    site_url_set(ctx)      every known site path (site URLs + working internal links)
    numbers_allowed(ctx)   numbers a text may contain without a source (the run year)
"""

from __future__ import annotations


def page_headers(ctx):
    """This page's response headers with lowercased names ({} when the fetch recorded none)."""
    headers = (ctx.get('http') or {}).get('headers')
    return {str(key).lower(): value for key, value in headers.items()} if isinstance(headers, dict) else {}


def owns_site_items(ctx):
    """Does this page emit the site-wide items (reported once per run)? Falls back to the home page when LoadReportsNode
    did not mark an owner. `crawlability_check.emits_site_items` keeps its own, richer fallback for that case."""
    return ctx.get('site_items_owner', ctx.get('is_home'))


def site_url_set(ctx):
    resources = {l['href'] for l in ctx['links'] if isinstance(l.get('href'), str) and l['href'].startswith('/')
                 and (l.get('status') is None or l['status'] < 400)}
    return {u['url'] for u in ctx['site_urls']} | resources


def numbers_allowed(ctx):
    return {ctx['run_date'][:4]}
