"""Shape guards for one model answer: required keys, text length, word count, string lists, enums, heading levels,
and the weak-wording patterns (self-reference, weak image alt). A failure raises ValueError with repair feedback.
"""

from __future__ import annotations

import re

from seo_agents.seo_optimization.content_validation.text_tokenization import lowercase_words_without_markup

SELF_REFERENCE = re.compile(r'\b(this page|on this page|click here|see above|below you will find|welcome to)\b', re.I)
WEAK_ALT = re.compile(r'(?i)^(?:image|img|photo|picture|screenshot|banner|icon|logo|untitled|[\w-]+\.(?:png|jpe?g|webp|gif|svg|avif))$')


def require_json_keys(answer, *keys):
    if not isinstance(answer, dict):
        raise ValueError('expected a JSON object')
    missing = [k for k in keys if k not in answer]
    if missing:
        raise ValueError('missing keys: ' + ', '.join(missing))


def text_length(text, low, high, name):
    if not isinstance(text, str) or not text.strip():
        raise ValueError(name + ' must be a non-empty string')
    length = len(text.strip())
    if not low <= length <= high:
        raise ValueError(f'{name} is {length} characters; must be {low}-{high}. Rewrite to fit.')
    return text.strip()


def check_word_count_in_range(text, low, high, name):
    """Raise ValueError unless the text has between `low` and `high` words."""
    count = len(lowercase_words_without_markup(text))
    if not low <= count <= high:
        raise ValueError(f'{name} is {count} words; must be {low}-{high}.')


def string_list(value, low, high, name):
    if not isinstance(value, list) or not low <= len(value) <= high or not all(isinstance(v, str) and v.strip() for v in value):
        raise ValueError(f'{name} must be a list of {low}-{high} non-empty strings')
    return [v.strip() for v in value]


def one_of(value, allowed, name):
    if value not in allowed:
        raise ValueError(name + ' must be one of ' + '|'.join(sorted(allowed)))
    return value


def heading_hierarchy(levels):
    previous = 1
    for level in levels:
        if level > previous + 1:
            raise ValueError(f'heading level jumps from H{previous} to H{level}; do not skip levels')
        previous = level
