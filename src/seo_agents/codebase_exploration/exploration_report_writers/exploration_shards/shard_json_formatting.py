"""Shared JSON helpers for every exploration shard: content-hash ids, compact/scrubbed values, JSON text, token estimate.

    short_content_hash()                 short sha1 content hash (ids: r_, img_, lnk_, ev_)
    route_id()                           'r_' + short_content_hash(url): the route id every shard refers to
    drop_empty_values_and_zero_counts()  drop None, '', [], {} and zero counts recursively
    strip_repository_root_paths()        replace absolute checkout paths with repo-relative ones
    compact_or_indented_json()           compact JSON (or indented for planner files)
    estimated_token_count()              rough token estimate (chars / 4)
"""

from __future__ import annotations

import hashlib
import json


def short_content_hash(text, n=10):
    return hashlib.sha1(str(text).encode()).hexdigest()[:n]


def route_id(page):
    return 'r_' + short_content_hash(page['url'])


def drop_empty_values_and_zero_counts(value):
    """Drop None, '', [], {} and zero counts recursively."""
    if isinstance(value, dict):
        out = {}
        for key, item in value.items():
            item = drop_empty_values_and_zero_counts(item)
            if item is None or item == '' or item == [] or item == {}:
                continue
            if item == 0 and not isinstance(item, bool) and (key == 'count' or key.endswith('_count')):
                continue
            out[key] = item
        return out
    if isinstance(value, list):
        return [drop_empty_values_and_zero_counts(v) for v in value if v is not None]
    return value


def strip_repository_root_paths(value, roots):
    """Recursively replace absolute checkout paths (`roots`) inside strings with repo-relative ones."""
    if isinstance(value, dict):
        return {k: strip_repository_root_paths(v, roots) for k, v in value.items()}
    if isinstance(value, list):
        return [strip_repository_root_paths(v, roots) for v in value]
    if isinstance(value, str):
        for root in roots:
            if root and root in value:
                value = value.replace(root + '/', '').replace(root, '.')
    return value


def compact_or_indented_json(obj, indent=None):
    """JSON text: compact separators when indent is None (shards), else indented (planner files)."""
    if indent is None:
        return json.dumps(obj, ensure_ascii=False, separators=(',', ':'), default=str)
    return json.dumps(obj, ensure_ascii=False, indent=indent, default=str)


def estimated_token_count(text):
    """Rough LLM token estimate: one token per four characters."""
    return len(text) // 4
