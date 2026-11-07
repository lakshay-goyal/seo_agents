"""Inline link guards: links only to known site paths, descriptive anchors, only a/strong/em/code inline markup.
"""

from __future__ import annotations

import re

from seo_agents.seo_optimization.content_validation.text_tokenization import strip_markup

GENERIC_ANCHORS = {'click here', 'here', 'read more', 'more', 'learn more', 'link', 'this', 'this link', 'go', 'details',
                   'see more', 'view', 'view more', 'continue', 'page'}
INLINE_LINK = re.compile(r'<a\s+href="([^"]+)"\s*>(.*?)</a>', re.I | re.S)


def inline_links(text):
    return INLINE_LINK.findall(text or '')


def check_anchor(anchor, name='anchor'):
    plain = strip_markup(anchor).strip().lower()
    if not plain or plain in GENERIC_ANCHORS or plain.startswith('http'):
        raise ValueError(f'{name} "{anchor}" is generic or empty; describe the target in 2-6 words')
    if len(plain.split()) > 10:
        raise ValueError(f'{name} "{anchor}" is too long (max 10 words)')


def check_inline_links_and_markup(text, allowed_urls, name):
    """Raise ValueError when a link targets an unknown site path or markup other than a/strong/em/code is used."""
    for href, anchor in inline_links(text):
        if href.startswith('/') and href.split('#')[0] not in allowed_urls:
            raise ValueError(f'{name} links to {href}, which is not a known site URL: {sorted(allowed_urls)[:12]}')
        check_anchor(anchor, name + ' anchor')
    if re.search(r'<(?!/?(a|strong|em|code)\b)[a-z]', text or '', re.I):
        raise ValueError(name + ' may only contain inline <a href>, <strong>, <em>, <code> markup')
