"""Check 7 (deterministic): accessible names for icon-only links, JS-only links, broken links."""

from __future__ import annotations


from seo_agents.seo_optimization.change_proposals import change_operations
from seo_agents.seo_optimization.seo_check_framework.check_result_shape import check_result
from seo_agents.seo_optimization.seo_check_framework.base_seo_check import BaseSeoCheck
from seo_agents.shared.workflow_support.url_host_names import url_hostname_without_www

# ====================================================================== 7. accessible names (deterministic)
KNOWN_NAMES = {'github.com': 'GitHub', 'gitlab.com': 'GitLab', 'linkedin.com': 'LinkedIn', 'x.com': 'X (Twitter)',
               'twitter.com': 'X (Twitter)', 'instagram.com': 'Instagram', 'facebook.com': 'Facebook', 'youtube.com': 'YouTube',
               'medium.com': 'Medium', 'dev.to': 'DEV', 'cal.com': 'Book a call', 'calendly.com': 'Book a call'}


def link_name(href):
    if href.startswith('mailto:'):
        return 'Email'
    if href.startswith('tel:'):
        return 'Phone'
    host = url_hostname_without_www(href)
    return KNOWN_NAMES.get(host) or (host.split('.')[0].title() if host else 'Link to ' + href)


def is_broken(status):
    """HTTP error status, except the ones bot-blocking sites answer to crawlers (401, 403, 429, 999)."""
    return isinstance(status, int) and status >= 400 and status not in (401, 403, 429, 999)


def broken_link_change(ctx, link):
    return change_operations.make_change(ctx, 'accessibility', 'links.broken', link['href'], '[VERIFY: working URL]',
                           target=change_operations.target_of(link.get('edit')), op='set_attr', confidence=0.7,
                           rationale=f'Link returns HTTP {link.get("status")}', extra={'link_id': link['id']})


def check_accessibility(ctx, prior=None, writer=None):
    changes, advice = [], []
    for link in ctx['links']:
        href = link.get('href') or ''
        if not link['renders']:
            continue
        if href in ('#', '') or href.lower().startswith('javascript:'):
            advice.append(change_operations.advice(ctx, 'accessibility', 'links.js_only', f'Link "{link["accessible_name"] or href}" has no crawlable '
                                     'href (#/javascript:); use a real URL so crawlers can follow it', impact='medium',
                                     evidence={'link_id': link['id']}))
            continue
        if link['accessible_name']:
            continue  # visible text, aria-label, img alt or title already name it (no false positives)
        edit = link.get('anchor_edit') or link.get('edit')
        changes.append(change_operations.make_change(ctx, 'accessibility', 'links.accessible_name', None, link_name(href),
                                       target=change_operations.target_of(edit, attr='aria-label', confidence=link.get('confidence')), op='set_attr',
                                       confidence=0.85, rationale='Icon-only link has no accessible name or anchor context',
                                       extra={'href': href, 'link_id': link['id']}))
        if is_broken(link.get('status')):
            changes.append(broken_link_change(ctx, link))
    for link in ctx['links']:
        if link['renders'] and link['accessible_name'] and is_broken(link.get('status')):
            changes.append(broken_link_change(ctx, link))
    return check_result(changes=changes, advice=advice)


class LinkAccessibilityCheck(BaseSeoCheck):
    """Check: Accessible names for icon-only links, JS-only links, broken links (deterministic)."""

    name = 'accessibility'
    skill = 'link-accessibility'
    seo_category = 'on_page'
    uses_model = False
    depends_on = ()

    def run(self, ctx, prior, writer):
        return check_accessibility(ctx, prior, writer)
