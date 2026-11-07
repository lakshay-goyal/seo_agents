"""Check 10 (deterministic): Open Graph and X card tags with a correctly sized share image."""

from __future__ import annotations

import re
from urllib.parse import urljoin, urlsplit

from seo_agents.seo_optimization.change_proposals import change_operations
from seo_agents.seo_optimization.change_proposals import expected_page_preview_renderer
from seo_agents.exploration_report_reader.page_field_accessors import field_value
from seo_agents.seo_optimization.seo_check_framework.check_change_targets import add_target
from seo_agents.seo_optimization.seo_check_framework.prior_check_result_readers import brand, plan_of
from seo_agents.seo_optimization.seo_check_framework.page_type_classification import page_type
from seo_agents.seo_optimization.seo_check_framework.check_result_shape import check_result
from seo_agents.seo_optimization.seo_check_framework.base_seo_check import BaseSeoCheck


# ====================================================================== 10. social meta (deterministic)
def absolute_share_image_url(ctx, src):
    """Absolute URL for a share image (social crawlers do not resolve relative og:image paths)."""
    src = whitespace_collapsed_text_or_unchanged(src)
    if not src or re.match(r'(?i)^(?:https?:|data:)', src):
        return src
    origin = ctx.get('origin') if isinstance(ctx.get('origin'), str) else ''
    if src.startswith('//'):
        return (urlsplit(origin).scheme or 'https') + ':' + src
    if not origin:
        return src
    base = (ctx.get('absolute_url') or origin + '/') if not src.startswith('/') else origin + '/'
    return urljoin(base, src)


def whitespace_collapsed_text_or_unchanged(text):
    """Whitespace collapsed and trimmed; non-strings are returned unchanged."""
    return re.sub(r'\s+', ' ', text).strip() if isinstance(text, str) else text


def og_locale(lang):
    """'en-US' -> 'en_US'; a bare language ('en') has no known region, so no og:locale is proposed."""
    match = re.match(r'^([a-z]{2,3})[-_]([a-z]{2})$', str(lang or '').strip(), re.I)
    return f'{match.group(1).lower()}_{match.group(2).upper()}' if match else None


def share_image(ctx):
    """og:image must be absolute and ~1200x630 (1.91:1); otherwise it is a client input, not a guess."""
    og = ctx['head'].get('og') or {}
    current = field_value(og.get('image'))
    if current:
        return absolute_share_image_url(ctx, current), None
    for image in ctx['images']:
        natural = image.get('natural') or []
        if image.get('src') and len(natural) == 2 and all(isinstance(n, (int, float)) and n > 0 for n in natural) \
                and natural[0] >= 1200 and 1.85 <= natural[0] / natural[1] <= 1.97:
            return absolute_share_image_url(ctx, image['src']), None
    return '[VERIFY: 1200x630 share image]', '1200x630 share image (og:image); page screenshots are the wrong size/aspect'


def check_social_meta(ctx, prior, writer=None):
    plan = plan_of(prior)
    title = plan.get('title') or ctx['title']
    description = plan.get('description') or ctx['description']
    name = brand(ctx, prior)
    og = ctx['head'].get('og') or {}
    tw = ctx['head'].get('twitter') or {}
    og_title = title
    if name and title:
        stripped = re.split(r'\s+[|—–-]\s+' + re.escape(name) + r'\s*$', title)[0]
        og_title = stripped if len(stripped) >= 10 else title
    image, needed = share_image(ctx)
    expected = [('og:title', og_title), ('og:description', description), ('og:type', 'article' if page_type(ctx, prior) == 'article' else 'website'),
                ('og:url', ctx['absolute_url'] or ctx['url']), ('og:image', image), ('og:site_name', name),
                ('og:locale', og_locale(ctx.get('lang'))), ('twitter:card', 'summary_large_image')]
    expected = [(k, e) for k, e in expected if e]
    inputs = []
    changes = []
    if not og and not tw:
        # nothing exists yet: one atomic insert (no per-tag + composite duplicates)
        change = change_operations.make_change(ctx, 'social_meta', 'head.social', None, dict(expected), target=add_target(ctx, 'head.social'),
                                 op='insert_node', confidence=0.85, html=expected_page_preview_renderer.head_tags(expected),
                                 rationale='Share preview (Open Graph / X card); social crawlers do not run JavaScript')
        changes.append(change)
    else:
        for key, exp in expected:
            group, prop = key.split(':', 1)
            cur_field = (og if group == 'og' else tw).get(prop)
            cur = field_value(cur_field)
            if whitespace_collapsed_text_or_unchanged(cur) == whitespace_collapsed_text_or_unchanged(exp):
                continue
            changes.append(change_operations.make_change(ctx, 'social_meta', 'head.' + key.replace(':', '.'), cur, exp,
                                           target=change_operations.target_of(cur_field, attr='content') or add_target(ctx, 'head.' + key),
                                           op='set_attr' if cur else 'insert_node', confidence=0.8, html=expected_page_preview_renderer.head_tags([(key, exp)]),
                                           rationale='Share preview (Open Graph / X card)'))
    if needed and changes:
        inputs.append(change_operations.client_input(ctx, needed, change=changes[0]['id'], field='head.og.image'))
        for change in changes:
            if change['field'] in ('head.social', 'head.og.image') and change['status'] == 'proposed':
                change['status'] = 'needs_input'
    return check_result(data={'expected': dict(expected)}, changes=changes, client_inputs=inputs)


class SocialMetaCheck(BaseSeoCheck):
    """Check: Open Graph and X card tags from the planned title/description and a sized share image (deterministic)."""

    name = 'social_meta'
    skill = 'social-meta'
    seo_category = 'on_page'
    uses_model = False
    depends_on = ()

    def run(self, ctx, prior, writer):
        return check_social_meta(ctx, prior, writer)
