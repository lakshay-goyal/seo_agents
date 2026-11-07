"""Collect source-lens ambiguities (one value, several candidate locations) as attribution gaps for the LLM resolver."""

from __future__ import annotations


def collect_gaps(pages, files, seen=()):
    """Source-lens ambiguities (e.g. one component used with different props) not already queued."""
    gaps, seen = [], {(g['page_id'], g['field']) for g in seen}

    def options(candidates):
        rows = []
        for index, candidate in enumerate(candidates[:10]):
            lines = files.get(candidate.get('file'), '').splitlines()
            line = candidate.get('line') or 0
            rows.append({'id': candidate.get('id') or 'c' + str(index + 1), **{k: v for k, v in candidate.items() if k not in {'id', 'tier'}},
                         'snippet': candidate.get('snippet') or (lines[line - 1].strip()[:200] if 0 < line <= len(lines) else '')})
        return rows
    for page in pages:
        items = [('/head/' + key, page['head'][key], 'value') for key in ('title', 'description')]
        items += [(f'/headings/{i}', h, 'text') for i, h in enumerate(page['headings'])]
        for pointer, item, value_key in items:
            if item.get('candidates') and (page['id'], pointer) not in seen:
                item['candidates'] = options(item['candidates'])
                gaps.append({'task': 'attribute_value', 'page_id': page['id'], 'url': page['url'], 'template': page['template'],
                             'field': pointer, 'observed': item.get(value_key), 'candidates': item['candidates']})
    return gaps
