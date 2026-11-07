"""Keyword text checks used by the validators: normalization, language script, question form, competitor brands.

    normalize_keyword()   NFKC, lowercase, straight quotes, single spaces, no edge punctuation
    matches_language()    the keyword is written in the page language's script
    reads_as_question()   '?' / '¿' or a question word of the page language first
    domain_label() / contains_phrase() / competitor_terms()   competitor brand terms a keyword must not contain
"""

from __future__ import annotations

import re
import unicodedata

QUESTION_WORDS_BY_LANGUAGE = {
    'en': {'who', 'what', 'when', 'where', 'why', 'how', 'which', 'whose', 'whom', 'can', 'could', 'is', 'are', 'was',
           'were', 'do', 'does', 'did', 'should', 'will', 'would', 'has', 'have', 'may', 'shall'},
    'es': {'qué', 'que', 'cómo', 'como', 'cuál', 'cuáles', 'cuándo', 'dónde', 'por', 'quién', 'cuánto', 'cuánta', 'es', 'puedo'},
    'de': {'was', 'wie', 'warum', 'wann', 'wo', 'wer', 'welche', 'welcher', 'welches', 'kann', 'ist', 'sind', 'gibt'},
    'fr': {'quoi', 'que', 'qu', 'comment', 'pourquoi', 'quand', 'où', 'qui', 'quel', 'quelle', 'quels', 'quelles', 'est'},
    'pt': {'o', 'que', 'como', 'qual', 'quais', 'quando', 'onde', 'por', 'quem', 'quanto', 'é', 'posso'},
    'it': {'cosa', 'che', 'come', 'perché', 'quando', 'dove', 'chi', 'quale', 'quali', 'quanto', 'è', 'posso'},
}
# Expected Unicode script(s) per page language (anything not listed is a Latin-script language).
LANG_SCRIPTS = {
    'ru': {'CYRILLIC'}, 'uk': {'CYRILLIC'}, 'bg': {'CYRILLIC'}, 'sr': {'CYRILLIC', 'LATIN'}, 'mk': {'CYRILLIC'},
    'be': {'CYRILLIC'}, 'kk': {'CYRILLIC'}, 'el': {'GREEK'}, 'ar': {'ARABIC'}, 'fa': {'ARABIC'}, 'ur': {'ARABIC'},
    'he': {'HEBREW'}, 'zh': {'CJK'}, 'ja': {'CJK', 'HIRAGANA', 'KATAKANA'}, 'ko': {'HANGUL'},
    'hi': {'DEVANAGARI'}, 'mr': {'DEVANAGARI'}, 'ne': {'DEVANAGARI'}, 'th': {'THAI'}, 'bn': {'BENGALI'},
    'ta': {'TAMIL'}, 'te': {'TELUGU'},
}
PUNCT_EDGES = '\'"`.,;:!?¿¡()[]{}<>|/\\-–—_*#@'


def normalize_keyword(text):
    """NFKC, lowercase, straight quotes, single spaces, no edge punctuation ('How to X?' -> 'how to x')."""
    text = unicodedata.normalize('NFKC', str(text or '')).replace('’', "'").replace('‘', "'")
    text = re.sub(r'\s+', ' ', text.lower()).strip()
    return text.strip(PUNCT_EDGES + ' ').strip()


def keyword_word_count(keyword):
    """Number of whitespace-separated words in a keyword."""
    return len(keyword.split())


def base_lang(lang):
    return (lang or 'en').split('-')[0].split('_')[0].lower() or 'en'


def letter_scripts(text):
    scripts = set()
    for char in text:
        if char.isalpha():
            try:
                scripts.add(unicodedata.name(char).split()[0])
            except ValueError:
                continue
    return scripts


def matches_language(keyword, lang):
    """Script check: Latin-script languages use only Latin letters; others need at least one native-script letter."""
    expected = LANG_SCRIPTS.get(base_lang(lang))
    scripts = letter_scripts(keyword)
    if not scripts:
        return False
    if expected is None:
        return scripts <= {'LATIN'}
    return bool(scripts & expected) and scripts <= expected | {'LATIN'}


def reads_as_question(raw, keyword, lang):
    if '?' in str(raw) or str(raw).lstrip().startswith('¿'):
        return True
    first = keyword.split(' ', 1)[0].replace("'", ' ').split(' ')[0]
    words = QUESTION_WORDS_BY_LANGUAGE.get(base_lang(lang), set()) | QUESTION_WORDS_BY_LANGUAGE['en']
    return first in words


def domain_label(domain):
    """'https://www.hub-spot.com/x' -> 'hub spot' (brand-ish label of a competitor domain)."""
    host = re.sub(r'^https?://', '', str(domain or '').lower()).split('/')[0]
    host = re.sub(r'^www\d?\.', '', host)
    label = host.split('.')[0] if '.' in host else host
    return label.replace('-', ' ').strip()


def contains_phrase(keyword, phrase):
    phrase = normalize_keyword(phrase)
    if not phrase:
        return False
    return re.search(r'(?<!\w)' + re.escape(phrase) + r'(?!\w)', keyword) is not None or \
        (' ' in phrase and phrase.replace(' ', '') in keyword.split())


def competitor_terms(business, competitor_keywords=()):
    """Normalized competitor brand terms: excluded_terms, competitor domains and competitor-keyword source domains."""
    own = normalize_keyword(business.brand) if business else ''
    terms = set()
    for term in (business.excluded_terms if business else []):
        terms.add(normalize_keyword(term))
    domains = list(business.competitors if business else []) + [c.competitor_url for c in competitor_keywords or []
                                                                if getattr(c, 'competitor_url', None)]
    for domain in domains:
        label = domain_label(domain)
        if len(label) >= 3:
            terms.add(normalize_keyword(label))
    return {t for t in terms if t and t != own and t not in own}
