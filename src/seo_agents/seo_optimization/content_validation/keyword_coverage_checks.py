"""Keyword coverage: does a text contain a researched query, does a heading cover a question, how much of a sentence
the page facts support.

    contains_query(text, query)            the exact phrase or all its non-stopword tokens (any order)
    covers_question(question, heading)     most of the question's content words are in the heading
    primary_in(text, primary, name)        raise ValueError when a short field misses the primary keyword
    support_ratio(sentence, corpus_tokens) share of the sentence's content words found in the page facts
"""

from __future__ import annotations

from seo_agents.seo_optimization.content_validation.keyword_density import phrase_count
from seo_agents.seo_optimization.content_validation.text_tokenization import (CONTENT_CHECK_STOPWORDS, content_tokens,
                                                                             lowercase_words_without_markup, strip_plural_s)

def contains_query(text, query):
    """The exact phrase, or every non-stopword token of it (word order may vary: "crm for startups" ~ "startup crm")."""
    if not text or not query:
        return False
    if phrase_count(text, query):
        return True
    tokens = {strip_plural_s(w) for w in lowercase_words_without_markup(query) if w not in CONTENT_CHECK_STOPWORDS}
    have = {strip_plural_s(w) for w in lowercase_words_without_markup(text)}
    return bool(tokens) and tokens <= have


def covers_question(question, heading, threshold=0.6, ignore=()):
    """A heading covers a question keyword when it holds most of the question's content words. Words in `ignore`
    (the brand / entity names) alone never make a match: most of the remaining words must match too."""
    wanted, have = content_tokens(question), content_tokens(heading)
    if not wanted or not have or len(wanted & have) / len(wanted) < threshold:
        return False
    skip = set().union(*(content_tokens(i) for i in ignore if i)) if ignore else set()
    rest = wanted - skip
    return not rest or len(rest & have) / len(rest) >= 0.5


def primary_in(text, primary, name):
    """The researched primary keyword must appear (phrase or all its tokens) in a short field (title / H1)."""
    if primary and not contains_query(text, primary):
        raise ValueError(f'{name} must contain the primary keyword "{primary}" once, naturally (word order may vary)')


def support_ratio(sentence, corpus_tokens, allowed_tokens=()):
    """Share of a sentence's content words that appear in the page facts (or are allowed, e.g. keyword words)."""
    tokens = content_tokens(sentence)
    if not tokens:
        return 1.0, []
    known = corpus_tokens | set(allowed_tokens)
    missing = sorted(t for t in tokens if t not in known)
    return round(1 - len(missing) / len(tokens), 2), missing
