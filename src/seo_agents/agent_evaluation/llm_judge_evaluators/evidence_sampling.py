"""Small helpers every judge evaluator uses to pick and shorten its evidence.

A judge cannot read every keyword, proposal or model call of a run (cost, and a model grades a long packet worse than
a short one), so each judge evaluator grades a SAMPLE. Two rules for the sample:

    deterministic    the same run always gives the same sample, so a rating that changes between two evaluations
                     of one run is the judge's noise and never the sampling's. No random numbers.
    spread           the first N items are usually the home page and its neighbours; taking items evenly from the
                     whole list (always including the first and the last) covers more kinds of page.

    evenly_spread_sample(items, size)   at most `size` items, evenly spread over `items`, in their original order
    shorten_text(text, limit)           the text cut to `limit` characters with a '... [+N chars]' marker
    text_list(value, count, chars)      a list of at most `count` short strings from whatever the report holds
    as_json_text(value)                 a string as it is, anything else as compact JSON text
    compact_fields(mapping, ...)        a dict with its long strings cut and its long lists shortened (one level)
    as_dict(value) / as_list(value)     the value when it has that type, else an empty one (reports are read
                                        defensively: an odd shape gives less evidence, never a crash)
    is_safe_file_stem(name)             True when a page id / article slug taken from a report can be used as a file
                                        name. The reports come from an agent that read an untrusted repository, so
                                        an id such as '../../secrets' must never become a path that is read and
                                        sent to the judge.
"""

import json
import re

SAFE_FILE_STEM = re.compile(r'[A-Za-z0-9][A-Za-z0-9._-]*')

TRUNCATED_MARKER = '... [+{} chars]'     # the same marker the run log uses (shared/observability/payload_summarizer.py)


def evenly_spread_sample(items, size):
    """At most `size` items of `items`: all of them when they fit, else `size` evenly spaced ones (first and last
    included), in the original order."""
    items = list(items)
    if size <= 0:
        return []
    if len(items) <= size:
        return items
    if size == 1:
        return items[:1]
    step = (len(items) - 1) / (size - 1)
    return [items[round(position * step)] for position in range(size)]


def shorten_text(text, limit):
    """`text` as a string of at most `limit` characters plus, when cut, a marker that says how much is missing."""
    if text is None:
        return None
    text = str(text)
    if len(text) <= limit:
        return text
    return text[:limit] + TRUNCATED_MARKER.format(len(text) - limit)


def as_dict(value):
    return value if isinstance(value, dict) else {}


def as_list(value):
    return value if isinstance(value, list) else []


def text_list(value, count, chars=200):
    """The first `count` string entries of a list, each shortened to `chars` (non-strings are skipped)."""
    return [shorten_text(item, chars) for item in as_list(value) if isinstance(item, str) and item.strip()][:count]


def as_json_text(value):
    """`value` as text: None stays None, a string stays as it is, any other JSON value becomes compact JSON."""
    if value is None or isinstance(value, str):
        return value
    return json.dumps(value, ensure_ascii=False, default=str)


def compact_fields(mapping, chars=300, items=8):
    """A report object made small enough to show the judge: strings cut to `chars`, lists cut to `items` entries,
    nested objects turned into (cut) JSON text, empty values dropped. Not a dict -> {}."""
    compact = {}
    for key, value in as_dict(mapping).items():
        if value in (None, '', [], {}):
            continue
        if isinstance(value, list):
            compact[key] = [shorten_text(as_json_text(item), chars) for item in value[:items]]
        elif isinstance(value, (str, dict)):
            compact[key] = shorten_text(as_json_text(value), chars)
        else:
            compact[key] = value
    return compact


def is_safe_file_stem(name):
    """True for a plain file name without folders ('p_42099b4af0', 'deploy-react-app'); False for anything else."""
    return isinstance(name, str) and bool(SAFE_FILE_STEM.fullmatch(name)) and '..' not in name
