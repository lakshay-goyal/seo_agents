"""PayloadSummarizer: turn any Python value (a tool argument, a workflow state, a model reply) into a small JSON-safe
value that fits in one log line.

    str                 kept, cut to `max_text_chars` with a '... [+N chars]' marker
    int / float / bool  kept (NaN and infinity become strings: they are not valid JSON)
    dict                at most `max_items` entries, each value summarized; then {'...': '+N more keys'}
    list / tuple / set  at most `max_items` entries, each summarized; then '... +N more items'
    bytes               '<N bytes>'
    Path                its string
    dataclass           summarized like a dict of its fields
    anything else       '<ClassName>' (an object's repr can be huge or hold secrets, so it is never logged)

Nesting deeper than `max_depth` becomes '<dict with N keys>' / '<list with N items>'. The whole result is then cut
to `max_total_chars` (as text) when it is still too large.
"""

import dataclasses
import json
import math
from pathlib import PurePath

TRUNCATED_MARKER = '... [+{} chars]'


class PayloadSummarizer:
    """`PayloadSummarizer().summarize(value)` -> a JSON-safe, size-limited copy of `value`."""

    def __init__(self, max_text_chars=2000, max_items=20, max_depth=4, max_total_chars=6000):
        self.max_text_chars = max_text_chars
        self.max_items = max_items
        self.max_depth = max_depth
        self.max_total_chars = max_total_chars

    def summarize(self, value):
        summary = self.summarize_value(value, depth=0)
        text = json.dumps(summary, ensure_ascii=False, default=str)
        if len(text) <= self.max_total_chars:
            return summary
        return self.shorten(text, self.max_total_chars)

    def shorten(self, text, limit):
        if len(text) <= limit:
            return text
        return text[:limit] + TRUNCATED_MARKER.format(len(text) - limit)

    def summarize_value(self, value, depth):
        if value is None or isinstance(value, bool):
            return value
        if isinstance(value, str):
            return self.shorten(value, self.max_text_chars)
        if isinstance(value, int):
            return value
        if isinstance(value, float):
            return value if math.isfinite(value) else str(value)
        if isinstance(value, (bytes, bytearray)):
            return '<' + str(len(value)) + ' bytes>'
        if isinstance(value, PurePath):
            return str(value)
        if dataclasses.is_dataclass(value) and not isinstance(value, type):
            value = {spec.name: getattr(value, spec.name, None) for spec in dataclasses.fields(value)}
        if isinstance(value, dict):
            return self.summarize_mapping(value, depth)
        if isinstance(value, (list, tuple, set, frozenset)):
            return self.summarize_sequence(value, depth)
        return '<' + type(value).__name__ + '>'

    def summarize_mapping(self, mapping, depth):
        if depth >= self.max_depth:
            return '<dict with ' + str(len(mapping)) + ' keys>'
        summary = {}
        for index, (key, item) in enumerate(mapping.items()):
            if index >= self.max_items:
                summary['...'] = '+' + str(len(mapping) - self.max_items) + ' more keys'
                break
            summary[str(key)] = self.summarize_value(item, depth + 1)
        return summary

    def summarize_sequence(self, sequence, depth):
        if depth >= self.max_depth:
            return '<' + type(sequence).__name__ + ' with ' + str(len(sequence)) + ' items>'
        items = list(sequence)
        summary = [self.summarize_value(item, depth + 1) for item in items[:self.max_items]]
        if len(items) > self.max_items:
            summary.append('... +' + str(len(items) - self.max_items) + ' more items')
        return summary
