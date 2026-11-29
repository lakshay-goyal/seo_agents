"""Topical similarity between two texts: a transparent bag-of-words cosine (unigrams + bigrams), 0..1.

    topic_terms(text)                 normalized terms (lower case, stop words removed, light plural/verb stemming)
    topic_term_counts(text)           Counter of topic_terms(text): a term-frequency vector
    term_count_similarity(l, r)       cosine of two term-frequency vectors; 0.0 when either side is empty
    topical_similarity(a, b)          term_count_similarity of the two texts' vectors
    shared_terms(a, b, limit)         the overlapping terms, cited as evidence ("both pages talk about ...")

Why not a model: relevance is checked for every prospect (hundreds per run). A deterministic measure is free,
repeatable and explains itself through `shared_terms`; an LLM is kept for the personalised outreach text.
"""

from __future__ import annotations

from collections import Counter
import math
import re
import itertools

STOP_WORDS = frozenset('''a about above after again against all also am an and any are as at be because been before being
below between both but by can could did do does doing down during each few for from further had has have having he her
here hers herself him himself his how i if in into is it its itself just let me more most my myself no nor not of off on
once only or other our ours ourselves out over own same she should so some such than that the their theirs them
themselves then there these they this those through to too under until up very was we were what when where which while
who whom why will with would you your yours yourself yourselves com www http https html page home blog post posts
read more new best top get one two use using also may like make via us'''.split())
WORD = re.compile(r"[a-z0-9][a-z0-9+#.\-]*[a-z0-9+#]|[a-z0-9]")


def stem(word):
    for suffix, keep in (('ies', 'y'), ('ing', ''), ('ed', ''), ('es', ''), ('s', '')):
        if word.endswith(suffix) and len(word) - len(suffix) >= 3 and not word.endswith('ss'):
            return word[:-len(suffix)] + keep
    return word


def topic_terms(text):
    words = [stem(w) for w in WORD.findall((text or '').lower()) if w not in STOP_WORDS and not w.isdigit()]
    words = [w for w in words if len(w) > 1]
    return words + [a + ' ' + b for a, b in itertools.pairwise(words)]


def topic_term_counts(text):
    return Counter(topic_terms(text))


def term_count_similarity(left, right):
    """Cosine of two topic_term_counts() vectors, rounded to 4 decimals (compute a text's vector once when it is
    compared with many others)."""
    if not left or not right:
        return 0.0
    dot = sum(left[t] * right[t] for t in left.keys() & right.keys())
    norm = math.sqrt(sum(v * v for v in left.values())) * math.sqrt(sum(v * v for v in right.values()))
    return round(dot / norm, 4) if norm else 0.0


def topical_similarity(a, b):
    return term_count_similarity(topic_term_counts(a), topic_term_counts(b))


def shared_terms(a, b, limit=8):
    left, right = Counter(topic_terms(a)), Counter(topic_terms(b))
    common = sorted(left.keys() & right.keys(), key=lambda t: (-(left[t] + right[t]), t))
    return common[:limit]
