"""Single source of truth for on-page limits, priorities and field groups.

Validators, skill prompts (via `{{NAME}}` / article `{{A.NAME}}` placeholders in SKILL.md) and the consolidation pass
all read these constants, so a prompt can never promise a limit the validator does not enforce (audit §8, §13).
"""

from __future__ import annotations

PAGE_CONTENT_LIMITS = {
    'TITLE_CHARS': (30, 60),
    'DESCRIPTION_CHARS': (120, 160),
    'H1_CHARS': (20, 70),
    'HEADING_CHARS': (3, 90),
    'H2_COUNT': (1, 8),
    'DIRECT_ANSWER_WORDS': (40, 60),
    'PARAGRAPH_MAX_WORDS': (1, 70),
    'FAQ_ITEMS': (0, 5),
    'FAQ_ITEMS_NAVIGATIONAL': (0, 3),
    'FAQ_ANSWER_WORDS': (25, 70),
    'ALT_CHARS': (5, 125),
    'ANCHOR_WORDS': (1, 6),
    'NAV_ANCHOR_WORDS': (1, 3),
    'NEW_LINKS': (0, 3),
    'ENTITY_PER_SECTION': (0, 1),
    'ENTITY_WORDS_PER_MENTION': (150, 150),
    'PRIMARY_PHRASE_PER_100_WORDS': (0, 1),
    'MAX_TERM_DENSITY_PCT': (0, 3.5),
    'DEFAULT_VIEW_CHANGES': (0, 15),
    'QUESTION_ANSWER_WORDS': (40, 60),   # AEO: a question keyword gets a direct answer of this length under its heading
    'QUOTABLE_PASSAGE_WORDS': (25, 90),  # GEO: a self-contained passage an answer engine can quote
    'CLAIM_SUPPORT_MIN': (0, 0.5),       # fact check: share of a sentence's content words found in the page facts
}


def render_content_limit_placeholders(text):
    """Replace `{{NAME}}` with "low-high" and `{{NAME.max}}` / `{{NAME.min}}` with one bound."""
    for name, (low, high) in PAGE_CONTENT_LIMITS.items():
        text = text.replace('{{' + name + '.max}}', str(high)).replace('{{' + name + '.min}}', str(low))
        text = text.replace('{{' + name + '}}', f'{low}-{high}')
    return text


# ------------------------------------------------------------------ new articles (content studio, `{{A.NAME}}` in skills)
ARTICLE_LIMITS = {
    'TITLE_CHARS': (30, 60), 'H1_CHARS': (20, 75), 'DESCRIPTION_CHARS': (120, 160), 'INTRO_WORDS': (40, 70),
    'H2_COUNT': (4, 12), 'WORDS': (900, 3500), 'TAKEAWAYS': (3, 5), 'TAGS': (3, 6), 'FAQ_ITEMS': (0, 6),
    'FAQ_ANSWER_WORDS': (25, 70), 'LIST_ITEMS': (2, 10), 'LIST_ITEM_WORDS': (1, 40), 'SLUG_WORDS': (2, 6),
    'SLUG_CHARS': (5, 60), 'ALT_CHARS': (5, 125), 'INTERNAL_LINKS': (3, 12), 'LINK_FROM': (1, 3),
    'SOURCE_MAX_AGE_DAYS': (0, 730), 'SMALL_NUMBER': (0, 12), 'COPY_SHINGLE_WORDS': (12, 12),
}


def render_article_limits(text):
    """Replace `{{A.NAME}}` with "low-high" and `{{A.NAME.max}}` / `{{A.NAME.min}}` with one bound (article skills)."""
    for name, (low, high) in ARTICLE_LIMITS.items():
        text = text.replace('{{A.' + name + '.max}}', str(high)).replace('{{A.' + name + '.min}}', str(low))
        text = text.replace('{{A.' + name + '}}', f'{low}-{high}')
    return text


# ------------------------------------------------------------------ priorities (real field names, audit §10 bug)
HIGH_FIELDS = ('head.title', 'head.description', 'headings.h1', 'content.direct_answer', 'technical.canonical',
               'technical.robots', 'technical.prerender', 'platform.prerender', 'platform.per_route_head',
               'platform.redirect', 'platform.soft_404', 'links.broken')
MEDIUM_FIELDS = ('headings.', 'content.', 'head.json_ld', 'images.', 'links.anchor', 'links.new', 'technical.',
                 'platform.', 'site.')
LOW_FIELDS = ('head.og', 'head.twitter', 'head.social', 'links.accessible_name', 'links.verify', 'freshness.')


def priority_for(field):
    if field in HIGH_FIELDS or any(field.startswith(f + '[') for f in HIGH_FIELDS):
        return 'high'
    if field.startswith(LOW_FIELDS):
        return 'low'
    if field.startswith(MEDIUM_FIELDS):
        return 'medium'
    return 'low'


IMPACT_RANK = {'high': 0, 'medium': 1, 'low': 2}

# Fields that belong to the document <head> (or are page-identity signals that must be per route).
HEAD_FIELDS = ('head.', 'technical.canonical', 'technical.robots', 'technical.lang')
# Fields that must never be placed in a shared shell/layout (they are page specific).
PAGE_SPECIFIC = HEAD_FIELDS + ('headings.h1', 'content.', 'links.new', 'freshness.')

# Personal / portfolio pages do not get a mandatory author box or "Last updated" line (audit §8).
CONTENT_SITE_TYPES = {'personal', 'business', 'ecommerce', 'publisher', 'docs', 'other'}
CONTENT_PAGE_TYPES = {'home', 'profile', 'about', 'contact', 'collection', 'article', 'product', 'docs', 'other'}
