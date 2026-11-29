"""Keyword density guards: no keyword stuffing, no over-repeated entity name, and the client's own terms kept.

    phrase_count(text, phrase)       whole-phrase occurrences
    density(text)                    term -> % of the content words
    no_stuffing(text, primary, ...)  primary phrase cap (once in short fields, ~1/100 words) + 3.5% term density
    keyword_caps(text, keywords)     the same caps for every researched keyword
    entity_count / entity_cap        the full entity name at most once per section and ~once per 150 words
    keeps_client_terms(text, corpus) reject a synonym that replaces the client's own word
"""

from __future__ import annotations

import re

from seo_agents.seo_optimization.content_validation.content_policy import PAGE_CONTENT_LIMITS
from seo_agents.seo_optimization.content_validation.text_tokenization import (CONTENT_CHECK_STOPWORDS,
                                                                             lowercase_ascii_words_without_markup,
                                                                             lowercase_word_set,
                                                                             lowercase_words_without_markup)

def phrase_count(text, phrase):
    if not phrase:
        return 0
    return len(re.findall(r'(?<![a-z0-9])' + re.escape(lowercase_ascii_words_without_markup(phrase)) + r'(?![a-z0-9])', lowercase_ascii_words_without_markup(text)))


def density(text):
    tokens = [w for w in lowercase_words_without_markup(text) if w not in CONTENT_CHECK_STOPWORDS and len(w) > 2]
    if not tokens:
        return {}
    counts = {}
    for token in tokens:
        counts[token] = counts.get(token, 0) + 1
    return {token: round(100.0 * count / len(tokens), 2) for token, count in counts.items()}


def no_stuffing(text, primary, *, name='text', short=False, protected=()):
    """short=True for title/description/heading: primary phrase at most once."""
    count = phrase_count(text, primary)
    total = len(lowercase_words_without_markup(text))
    limit = 1 if short else max(3, total // 100 + 1)
    if count > limit:
        raise ValueError(f'{name} repeats "{primary}" {count} times (max {limit}); use synonyms/entities instead.')
    if not short and total >= 150:
        allowed = {w for p in protected for w in lowercase_words_without_markup(p)}
        dense = sorted(((t, p) for t, p in density(text).items() if p > 3.5 and t not in allowed), key=lambda x: -x[1])
        if dense:
            listed = ', '.join(f'"{t}" {p}%' for t, p in dense)
            raise ValueError(f'{name}: term density above 3.5% for {listed}. Cut repeated sentences or merge them; '
                             'keep the client\'s own terms (do not swap them for synonyms). Proper names are exempt.')
    if re.search(r'(\b[\w-]+\b)(?:\s*,\s*\1\b){2,}', text or '', re.I):
        raise ValueError(name + ' contains a repeated keyword list')


def keyword_caps(text, keywords, *, name='text', short=False, protected=()):
    """Every researched keyword obeys the same caps as the primary (no_stuffing): once in short fields, ~1/100 words."""
    for keyword in keywords:
        if keyword:
            no_stuffing(text, keyword, name=name, short=short, protected=protected)


def entity_count(text, entity):
    if not entity:
        return 0
    return phrase_count(text, entity)


def entity_cap(units, entity, name='text'):
    """units: [(label, text)]. Full entity name at most once per unit and ~once per 150 words overall."""
    if not entity or len(lowercase_words_without_markup(entity)) < 2:
        return
    per_unit = PAGE_CONTENT_LIMITS['ENTITY_PER_SECTION'][1]
    total_words = 0
    total = 0
    for label, text in units:
        count = entity_count(text, entity)
        total += count
        total_words += len(lowercase_words_without_markup(text))
        if count > per_unit:
            raise ValueError(f'{name}: {label} names "{entity}" {count} times (max {per_unit} per section). '
                             'After the first mention use a pronoun or the first name.')
    allowed = max(2, total_words // PAGE_CONTENT_LIMITS['ENTITY_WORDS_PER_MENTION'][1] + 1)
    if total > allowed:
        raise ValueError(f'{name}: "{entity}" appears {total} times in {total_words} words (max {allowed}). '
                         'Use pronouns after the first mention in each section.')


SYNONYMS = {
    'web': {'browser', 'internet', 'online'}, 'app': {'application'}, 'apps': {'applications'},
    'engineer': {'developer', 'programmer'}, 'developer': {'engineer', 'programmer'},
    'build': {'craft', 'create'}, 'building': {'crafting', 'creating'}, 'builds': {'crafts', 'creates'},
    'projects': {'works', 'creations'}, 'blog': {'journal'}, 'posts': {'articles', 'entries'},
    'books': {'titles', 'reads'}, 'shop': {'store'}, 'store': {'shop'}, 'products': {'items', 'goods'},
    'customers': {'clients'}, 'clients': {'customers'},
}


def keeps_client_terms(text, corpus, name='text'):
    """Reject a synonym the client never uses when the client's own word for it is on the page."""
    have = lowercase_word_set(corpus)
    new = set(lowercase_words_without_markup(text))
    for own, alternatives in SYNONYMS.items():
        if own in have:
            swapped = sorted(a for a in alternatives if a in new and a not in have)
            if swapped and own not in new:
                raise ValueError(f'{name} replaces the client\'s term "{own}" with "{swapped[0]}"; keep "{own}".')
