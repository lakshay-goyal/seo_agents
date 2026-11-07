"""Shape the element index into the compact plain-dict payload a generated extractor script receives as `index`.

    ELEMENT_FIELDS    the element-record fields a script may read
    compact_index()   elements grouped by file, plus data, i18n and refs; drops bulky text fields over the byte budget
Part of the DEPRECATED opt-in path (SEO_RUN_LLM_AGENTS=1).
"""

import json

ELEMENT_FIELDS = ('id', 'line', 'col', 'end_line', 'tag', 'kind', 'attrs', 'text', 'text_literal', 'parent',
                  'section', 'heading_level', 'component_ref', 'dynamic_attrs', 'spread_props', 'raw_text')


def compact_index(element_index, budget_bytes=24_000_000):
    """Plain-dict element index for generated scripts: elements grouped by file, plus data, i18n and refs."""
    if not element_index:
        return {}
    by_file = {}
    for element in element_index.get('elements', []):
        by_file.setdefault(element['file'], []).append({key: element[key] for key in ELEMENT_FIELDS if key in element})
    compact = {'elements_by_file': by_file,
               'data': [{key: record.get(key) for key in ('id', 'file', 'pointer', 'line', 'value', 'kind', 'i18n_key', 'locale')}
                        for record in element_index.get('data', [])],
               'i18n': element_index.get('i18n', {}),
               'refs': [{key: ref.get(key) for key in ('file', 'line', 'kind', 'spec', 'resolved')}
                        for ref in element_index.get('refs', [])]}
    if len(json.dumps(compact, ensure_ascii=False).encode()) > budget_bytes:
        # Keep structure; drop the bulkiest optional fields first.
        for elements in by_file.values():
            for element in elements:
                element.pop('text', None)
                element.pop('raw_text', None)
        compact['data'] = compact['data'][:20_000]
    return compact
