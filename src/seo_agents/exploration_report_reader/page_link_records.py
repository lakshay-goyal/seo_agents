"""Link rows for one page: stable link ids, off-site (external) links and the page's place in the internal link graph."""

from __future__ import annotations

import hashlib

from seo_agents.exploration_report_reader import page_field_accessors
from seo_agents.shared.workflow_support.url_host_names import url_hostname_without_www


def link_records(page):
    """Links with stable ids (href + anchor + DOM order) so rewrites never hit "the first link with that href"."""
    out, seen = [], {}
    for position, link in enumerate(page_field_accessors.links_out(page)):
        href = link.get('href')
        if not isinstance(href, str):
            continue
        anchor = page_field_accessors.whitespace_collapsed_text_or_none(link.get('anchor')) or ''
        nth = seen.get((href, anchor), 0)
        seen[(href, anchor)] = nth + 1
        lid = 'lnk_' + hashlib.sha1(f'{href}|{anchor}|{nth}'.encode()).hexdigest()[:8]
        name = anchor or page_field_accessors.whitespace_collapsed_text_or_none(link.get('aria_label')) or page_field_accessors.whitespace_collapsed_text_or_none(link.get('img_alt')) or page_field_accessors.whitespace_collapsed_text_or_none(link.get('title'))
        out.append({**link, 'id': lid, 'position': position, 'anchor': anchor, 'accessible_name': name,
                    'renders': link.get('visible') is not False and link.get('live') != ''})
    return out


def url_hostname_without_www_or_empty(url):
    """url_hostname_without_www(url): lowercase hostname with a leading 'www.' removed; '' when unparsable."""
    try:
        return url_hostname_without_www(url)
    except ValueError:
        return ''


def external_link_rows(links, origin):
    """Off-site links: absolute (or protocol-relative) hrefs whose host differs from the canonical origin's host."""
    own = url_hostname_without_www_or_empty(origin) if origin else ''
    out = []
    for l in links:
        href = l.get('href')
        if not isinstance(href, str):
            continue
        absolute = href.lower().startswith(('http://', 'https://', '//'))
        if not absolute or (l.get('kind') not in (None, 'absolute') and l.get('kind') != 'external'):
            continue
        host = url_hostname_without_www_or_empty('https:' + href if href.startswith('//') else href.strip())
        if not host or (own and host == own):
            continue
        out.append({'id': l['id'], 'href': href, 'anchor': l['accessible_name'], 'status': l.get('status')})
    return out


def page_link_graph_fields(page):
    """{in_count, click_depth, orphan_candidate} from a page record; None for missing or ill-typed values."""
    links = page.get('links') if isinstance(page.get('links'), dict) else {}
    in_count, depth, orphan = links.get('in_count'), links.get('click_depth'), links.get('orphan_candidate')
    return {'in_count': in_count if isinstance(in_count, int) else None, 'click_depth': depth if isinstance(depth, int) else None,
            'orphan_candidate': orphan if isinstance(orphan, bool) else None}
