"""BacklinkVerifier: what a live check of one linking page sees right now (never from cache).

For the page URL a publisher reported (or a previously verified placement):
    reachable          HTTP status < 400 after redirects
    check_skipped      the page was NOT checked (fetching off, robots.txt disallow, client domain unknown): unknown,
                       never "lost"
    link_found         a VISIBLE <a href> on the page points to the client domain (hidden links do not count)
    target_matches     the link points to the expected page (False: it links to another client page)
    rel / qualifies_as rel="sponsored" -> sponsored, "ugc" -> ugc, "nofollow" -> nofollow, else followed
                       (Google treats these as hints; a qualified link is still a real, useful reference)
    page_noindex       meta robots or X-Robots-Tag noindex: the page may not be in Google's index at all
    page_nofollow      page-level nofollow: none of the page's links are followed
    canonical          a canonical pointing to another URL means Google may index another version of the page
    redirected         the reported URL redirects (the link lives on the final URL)
    context            the text around the link and its hash, to notice when the paragraph is rewritten
"""

from __future__ import annotations

import hashlib

from seo_agents.off_page_seo.off_page_domain_models import LinkObservation, normalize_url_for_identity
from seo_agents.off_page_seo.publisher_inspection.html_document_parser import parse_html_document
from seo_agents.off_page_seo.publisher_inspection.publisher_page_signals import host_of
from seo_agents.shared.workflow_support.utc_timestamp import utc_now_iso_with_z_suffix

QUALIFIER_PRIORITY = ('sponsored', 'ugc', 'nofollow')


def qualification(rel, page_nofollow):
    for value in QUALIFIER_PRIORITY:
        if value in rel:
            return value
    return 'nofollow' if page_nofollow else 'followed'


def context_hash(text):
    return hashlib.sha1(' '.join((text or '').lower().split()).encode('utf-8')).hexdigest()[:12] if text else None


class BacklinkVerifier:
    """Tool: verify(page_url, client_domain, expected_target=None) -> LinkObservation."""

    def __init__(self, page_client, now=utc_now_iso_with_z_suffix):
        self.page_client = page_client
        self.now = now

    def verify(self, page_url, client_domain, expected_target=None):
        client = (client_domain or '').lower().removeprefix('www.')
        if not client:
            return LinkObservation(checked_at=self.now(), page_url=page_url, http_status=None, final_url=None,
                                   reachable=False, link_found=False, check_skipped=True,
                                   error='client domain unknown (pass --site-url): cannot tell which links are ours')
        page = self.page_client.fetch(page_url, use_cache=False)
        observation = LinkObservation(checked_at=self.now(), page_url=page_url, http_status=page.status,
                                      final_url=page.final_url, reachable=page.ok, link_found=False,
                                      redirected=bool(page.redirected), error=page.error,
                                      check_skipped=bool(getattr(page, 'skipped', False)))
        if not page.ok:
            return observation
        document = parse_html_document(page.html, page.final_url or page_url)
        header_robots = {t.strip() for t in str(page.headers.get('x-robots-tag') or '').lower().split(',') if t.strip()}
        robots = document.meta_robots | header_robots
        observation.page_noindex = 'noindex' in robots or 'none' in robots
        observation.page_nofollow = 'nofollow' in robots or 'none' in robots
        if document.canonical:
            observation.canonical_url = document.canonical
            observation.canonical_points_elsewhere = (normalize_url_for_identity(document.canonical)
                                                      != normalize_url_for_identity(page.final_url or page_url))
        ours = [l for l in document.links if host_of(l.href) and (host_of(l.href) == client
                                                                  or host_of(l.href).endswith('.' + client))]
        links = [l for l in ours if not l.hidden]
        if not links:
            if ours:
                observation.error = 'a link to the client exists but is hidden (CSS / hidden attribute): not counted'
            return observation
        expected = normalize_url_for_identity(expected_target) if expected_target else None
        matching = [l for l in links if expected and normalize_url_for_identity(l.href) == expected]
        link = matching[0] if matching else links[0]
        observation.target_matches = bool(matching) if expected else None
        observation.link_found = True
        observation.href = link.href
        observation.anchor_text = link.text
        observation.rel = list(link.rel)
        observation.qualifies_as = qualification(link.rel, observation.page_nofollow)
        observation.context_text = link.context[:400]
        observation.context_hash = context_hash(link.context)
        return observation
