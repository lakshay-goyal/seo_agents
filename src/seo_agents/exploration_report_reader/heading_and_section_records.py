"""Heading rows and heading-grouped sections of one page, each flagged when its text comes from data files."""

from __future__ import annotations

from seo_agents.exploration_report_reader import page_field_accessors

DATA_DRIVEN_EDIT_KINDS = {'json', 'yaml', 'toml', 'markdown', 'i18n', 'cms'}


def heading_records(page):
    rows = []
    for h in page_field_accessors.headings(page):
        edit = h.get('edit') or {}
        data_driven = edit.get('kind') in DATA_DRIVEN_EDIT_KINDS or bool(edit.get('template') or edit.get('composed_from')) \
            or edit.get('kind') == 'computed'
        rows.append({'level': h.get('level'), 'text': page_field_accessors.whitespace_collapsed_text_or_none(h.get('text')), 'edit': h.get('edit'), 'method': h.get('method'),
                     'confidence': h.get('confidence'), 'in_main': h.get('section') not in ('header', 'nav', 'footer', 'aside'),
                     'data_driven': data_driven, 'visible': h.get('visible') if isinstance(h.get('visible'), bool) else None,
                     'section': h.get('section')})
    return rows


def sections_with_flags(page):
    sections = page_field_accessors.current_sections(page)
    for s in sections:
        kinds = [(b.get('edit') or {}).get('kind') for b in s['blocks']]
        data = sum(1 for k in kinds if k in DATA_DRIVEN_EDIT_KINDS)
        s['data_driven'] = bool(kinds) and data >= max(1, len(kinds) / 2)
    return sections
