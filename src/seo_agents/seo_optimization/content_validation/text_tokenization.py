"""Text tokenisation shared by every content check: markup stripping, word tokens, stopwords, shingles, similarity.

    strip_markup(text)                        HTML tags removed, entities unescaped
    lowercase_words_without_markup(text)      lowercase word tokens
    lowercase_word_set(text)                  the distinct lowercase word tokens (frozenset)
    lowercase_ascii_words_without_markup(text) a-z 0-9 % $ . + only, whitespace collapsed (for comparing texts)
    shingles(text, n)                         n-word shingles (copy detection)
    strip_plural_s(token) / content_tokens(text)  meaningful, lightly stemmed words (coverage / support matching)
    token_jaccard_similar(a, b, threshold)    token Jaccard similarity of two short texts
    strings_in(value, skip)                   every string inside a JSON-like value (a change value, a JSON-LD node)
"""

from __future__ import annotations

from functools import lru_cache
import html
import re

CONTENT_CHECK_STOPWORDS = set('''a an and are as at be by for from has have i i'm in is it its my of on or our that the their this to
was we were what when where which who why will with you your me how can do does about into than then also not but
so if all any more most other some such only own same too very just over under again further once here there'''.split())
QUESTION_AND_FILLER_WORDS = {'what', 'how', 'why', 'who', 'when', 'where', 'which', 'whose', 'is', 'are', 'can', 'does', 'do', 'should',
                             'best', 'way', 'ways', 'get', 'need'}
FILLER = {'he', 'him', 'his', 'she', 'her', 'hers', 'they', 'them', 'theirs', 'us', 'it', 'its', 'you', 'yours', 'page', 'pages',
          'site', 'website', 'content', 'through', 'via', 'each', 'every', 'also', 'well', 'like', 'using', 'use', 'here',
          'there', 'see', 'find', 'read', 'learn', 'explore', 'visit', 'check', 'including', 'include', 'includes'}
SENTENCE_SPLIT = re.compile(r'(?<=[.!?])\s+')


def strip_markup(text):
    if not isinstance(text, str):
        return ''
    return html.unescape(re.sub(r'<[^>]+>', ' ', text))


WORD_TOKEN = re.compile(r"[a-z0-9][a-z0-9'+.#-]*")


@lru_cache(maxsize=8192)
def _lowercase_word_tuple(text):
    return tuple(WORD_TOKEN.findall(strip_markup(text).lower()))


def lowercase_words_without_markup(text):
    """Lowercase word tokens of the text with markup stripped (a-z/0-9 start; ' + . # - allowed inside). The tokens of
    a text are computed once (checks compare the same titles, headings and copy many times per run)."""
    if not isinstance(text, str):
        return []
    return list(_lowercase_word_tuple(text))


@lru_cache(maxsize=1024)
def _lowercase_word_frozenset(text):
    return frozenset(_lowercase_word_tuple(text))


def lowercase_word_set(text):
    """The distinct lowercase_words_without_markup words of a text, as a frozenset (computed once per text: a page's
    corpus is compared with many proposed texts)."""
    if not isinstance(text, str):
        return frozenset()
    return _lowercase_word_frozenset(text)


def shingles(text, n=8):
    tokens = lowercase_words_without_markup(text)
    return {' '.join(tokens[i:i + n]) for i in range(max(0, len(tokens) - n + 1))}


def lowercase_ascii_words_without_markup(text):
    """Markup stripped, lowercased, only a-z 0-9 % $ . + kept, whitespace collapsed (for comparing texts)."""
    return re.sub(r'\s+', ' ', re.sub(r'[^a-z0-9%$.+ ]+', ' ', strip_markup(text).lower())).strip()


def strip_plural_s(token):
    """Drop one trailing 's' (not 'ss') from tokens longer than three characters."""
    return token[:-1] if len(token) > 3 and token.endswith('s') and not token.endswith('ss') else token


def content_tokens(text):
    """Meaningful words (no stopwords / question words), lightly stemmed, for coverage and support matching."""
    tokens = (w.strip(".'-") for w in lowercase_words_without_markup(text))
    return {strip_plural_s(t) for t in tokens if len(t) > 2 and t not in CONTENT_CHECK_STOPWORDS and t not in QUESTION_AND_FILLER_WORDS and t not in FILLER}


def token_jaccard_similar(a, b, threshold=0.75):
    """Token Jaccard similarity of two short texts (FAQ question vs heading)."""
    left = {w for w in lowercase_words_without_markup(a) if w not in CONTENT_CHECK_STOPWORDS}
    right = {w for w in lowercase_words_without_markup(b) if w not in CONTENT_CHECK_STOPWORDS}
    if not left or not right:
        return lowercase_ascii_words_without_markup(a) == lowercase_ascii_words_without_markup(b)
    return len(left & right) / len(left | right) >= threshold


def strings_in(obj, skip=frozenset()):
    """Every string in a JSON-like value, skipping dict entries whose key is in `skip`."""
    if isinstance(obj, str):
        yield obj
    elif isinstance(obj, dict):
        for key, item in obj.items():
            if key not in skip:
                yield from strings_in(item, skip)
    elif isinstance(obj, list):
        for item in obj:
            yield from strings_in(item, skip)
