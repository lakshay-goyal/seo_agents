"""Byte budget for every tool answer: OUTPUT_BYTES, encoded_size(), page_records() and text_chunk().

page_records() pages a record list and text_chunk() cuts a text, each within the byte budget and with a
recovery cursor (next_offset), so the model can always continue where an answer was cut.
Part of the DEPRECATED opt-in path (deprecated_llm_category_extractors/, SEO_RUN_LLM_AGENTS=1).
"""

import json

OUTPUT_BYTES = 16_000


def encoded_size(value):
    return len(json.dumps(value, ensure_ascii=False).encode())


def page_records(records, offset=0, limit=100, budget=OUTPUT_BYTES):
    """One page of records within a byte budget. Sizes accumulate incrementally (no quadratic re-serialise)."""
    offset = max(0, offset)
    selected, size = [], 2
    for row in records[offset:offset + limit]:
        row_size = encoded_size(row) + 2
        if size + row_size > budget - 1500:
            if not selected:
                selected.append({'record_id': row.get('record_id', offset), 'oversized_record': True,
                                 'preview_json': json.dumps(row, ensure_ascii=False)[:800]})
            break
        selected.append(row)
        size += row_size
    return {'records': selected, 'total': len(records),
            'next_offset': offset + len(selected) if offset + len(selected) < len(records) else None,
            'truncated': offset + len(selected) < len(records) or any(r.get('oversized_record') for r in selected)}


def text_chunk(text, offset, metadata, budget=OUTPUT_BYTES, field='text'):
    offset = max(0, min(offset, len(text)))
    low, high = 0, min(len(text) - offset, budget)
    while low < high:
        middle = (low + high + 1) // 2
        candidate = {**metadata, field: text[offset:offset + middle], 'offset': offset,
                     'next_offset': offset + middle, 'truncated': True}
        if encoded_size(candidate) <= budget - 200:
            low = middle
        else:
            high = middle - 1
    end = offset + low
    return {**metadata, field: text[offset:end], 'offset': offset,
            'next_offset': end if end < len(text) else None, 'truncated': end < len(text)}
