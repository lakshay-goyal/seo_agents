"""Page-level text facts: absolute URLs, the page URL, visible text, the H1, the title head and meta tag values.

Every other fact module builds on these helpers (clean_label above all).
"""

from __future__ import annotations

import re
from urllib.parse import quote, urljoin

from seo_agents.seo_optimization.json_ld_structured_data.json_ld_vocabulary import lowercase_unicode_words_without_tags, plain_text

SEPARATORS = re.compile(r'\s+[|—–:·-]\s+')


def absolute_percent_encoded_url_or_none(ctx, src):
    """Absolute, percent-encoded URL resolved against the page (// -> https:); None when empty or no origin is known."""
    if not isinstance(src, str) or not src:
        return None
    src = src.strip()
    if src.startswith('//'):
        src = 'https:' + src
    if not re.match(r'^https?://', src):
        origin = (ctx.get('origin') or '').rstrip('/')
        if not origin:
            return None
        base = ctx.get('absolute_url') or origin + (ctx.get('url') or '/')
        src = urljoin(base, src)
    return quote(src, safe=":/?#[]@!$&'()*+,;=%~")


def page_url(ctx):
    return ctx.get('absolute_url') or absolute_percent_encoded_url_or_none(ctx, ctx.get('url') or '/')


def visible_text(ctx, plan=None):
    """Normalized visible text of the page after the proposal lands (current copy + the plan's new copy)."""
    rows = [ctx.get('title'), ctx.get('description'), ctx.get('corpus')] + list(ctx.get('copy') or [])
    rows += [b.get('text') for s in ctx.get('sections') or [] for b in s.get('blocks') or []]
    rows += [s.get('heading') for s in ctx.get('sections') or []]
    plan = plan or {}
    rows += [plan.get(k) for k in ('title', 'description', 'h1', 'direct_answer')]
    rows += [o.get('text') for o in plan.get('outline') or []]
    for s in plan.get('sections') or []:
        rows.append(s.get('heading'))
        for b in s.get('blocks') or []:
            rows.append(b.get('text'))
            rows += list(b.get('items') or [])
    for q in plan.get('faq') or []:
        rows += [q.get('question'), q.get('answer')]
    return ' \n '.join(lowercase_unicode_words_without_tags(plain_text(r)) for r in rows if isinstance(r, str) and r)


def clean_label(text):
    return re.sub(r'\s+', ' ', re.sub(r'[.:;,\s]+$', '', plain_text(text or ''))).strip() or None


def current_h1(ctx):
    for h in ctx.get('headings') or []:
        if h.get('level') == 1 and h.get('text'):
            return clean_label(h['text'])
    return None


def title_head(title):
    """'Pricing — Acme' -> 'Pricing' (first title segment)."""
    parts = [p.strip() for p in SEPARATORS.split(title or '') if p.strip()]
    return parts[0] if parts else None


def meta_value(ctx, *names):
    names = {n.lower() for n in names}
    for row in ctx.get('meta_tags') or []:
        key = str(row.get('property') or row.get('name') or row.get('itemprop') or '').lower()
        if key in names and isinstance(row.get('content'), str) and row['content'].strip():
            return row['content'].strip()
    return None
