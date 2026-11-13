"""Number grounding: every number (digits or spelled out) in a generated text must appear in the page facts.

    extract_numbers(text)            digit numbers as (token, digits) pairs ([VERIFY: ...] notes skipped)
    spelled_numbers(text)            spelled-out counts ("two years", "twenty-five projects") as (token, digits)
    corpus_numbers(corpus)           every number the page facts contain
    ungrounded_numbers(text, corpus) numbers of the text that the facts do not contain
    require_numbers_grounded(...)    raise ValueError when a number is not grounded (no invented facts)

The numbers of a corpus are read once per corpus text (numbers_in_corpus, cached): every check and validator of a page
grounds against the same page corpus many times.
"""

from __future__ import annotations

from functools import lru_cache
import re

from seo_agents.seo_optimization.content_validation.text_tokenization import lowercase_word_set, strip_markup

VERIFY = re.compile(r'\[VERIFY:[^\]]*\]')
NUMBER = re.compile(r'(?<![\w/#.-])(?:[$€£₹]\s?)?\d[\d,]*(?:\.\d+)?\s?(?:%|\+|k|m|x)?(?![\w])', re.I)
FOUR_DIGIT_YEAR_IN_TEXT = re.compile(r'\b(19|20)\d{2}\b')
NUMBER_WORD_VALUES = {'two': 2, 'three': 3, 'four': 4, 'five': 5, 'six': 6, 'seven': 7, 'eight': 8, 'nine': 9, 'ten': 10,
                      'eleven': 11, 'twelve': 12, 'thirteen': 13, 'fourteen': 14, 'fifteen': 15, 'sixteen': 16, 'seventeen': 17,
                      'eighteen': 18, 'nineteen': 19, 'twenty': 20, 'thirty': 30, 'forty': 40, 'fifty': 50, 'sixty': 60,
                      'seventy': 70, 'eighty': 80, 'ninety': 90, 'hundred': 100, 'thousand': 1000, 'million': 1000000,
                      'dozen': 12, 'dozens': 12, 'hundreds': 100, 'thousands': 1000, 'millions': 1000000}
# "one" is excluded on purpose: it is a pronoun far more often than a count ("one of the ...").
SPELLED = re.compile(r'\b(' + '|'.join(sorted(NUMBER_WORD_VALUES, key=len, reverse=True)) + r')(?:[- ](' +
                     '|'.join(k for k in NUMBER_WORD_VALUES if NUMBER_WORD_VALUES[k] < 10) + r'))?\b', re.I)


def extract_numbers(text):
    plain = VERIFY.sub(' ', strip_markup(text))
    found = []
    for match in NUMBER.finditer(plain):
        token = match.group(0).strip()
        digits = re.sub(r'[^\d.]', '', token).strip('.')
        if digits:
            found.append((token, digits))
    return found


def spelled_numbers(text):
    """Spelled-out counts ("two years", "twenty-five projects") as (token, digits) pairs."""
    plain = VERIFY.sub(' ', strip_markup(text))
    found = []
    for match in SPELLED.finditer(plain):
        value = NUMBER_WORD_VALUES[match.group(1).lower()] + (NUMBER_WORD_VALUES[match.group(2).lower()] if match.group(2) else 0)
        found.append((match.group(0), str(value)))
    return found


@lru_cache(maxsize=512)
def numbers_in_corpus(corpus):
    """Every number the corpus contains (digits and spelled out, as digits), as a frozenset."""
    digits = set(re.sub(r'[^\d.]', '', m.group(0)).strip('.') for m in NUMBER.finditer(corpus))
    return frozenset(digits | {d for _, d in spelled_numbers(corpus)})


def corpus_numbers(corpus):
    """Every number (digits and spelled out, as digits) the corpus contains."""
    return set(numbers_in_corpus(corpus or ''))


def ungrounded_numbers(text, corpus, allowed=()):
    """Digits AND spelled-out numbers must appear in the visible-text corpus (audit §10: "two years" passed before)."""
    known = numbers_in_corpus(corpus or '') | {str(a) for a in allowed}
    corpus_words = lowercase_word_set(corpus)
    bad = [token for token, digits in extract_numbers(text) if digits not in known]
    bad += [token for token, digits in spelled_numbers(text)
            if digits not in known and token.lower() not in corpus_words]
    return bad


def require_numbers_grounded(text, corpus, name='text', allowed=()):
    missing = ungrounded_numbers(text, corpus, allowed)
    if missing:
        raise ValueError(f'{name} contains numbers not found in the packet facts: {missing[:6]}. '
                         'Remove them or write [VERIFY: ...] instead (no invented facts).')
