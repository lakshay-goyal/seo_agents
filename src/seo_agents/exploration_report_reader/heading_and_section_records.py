"""Heading rows and heading-grouped sections of one page, each flagged when its text comes from data files."""

from __future__ import annotations

from seo_agents.exploration_report_reader import page_field_accessors
from seo_agents.shared.exploration_contract.page_field_record import (DATA_DRIVEN_EDIT_KINDS, EDIT_KIND_COMPUTED, edit_kind,
                                                                       field_confidence, field_edit, field_method)


def heading_is_data_driven(edit):
    """The heading's text comes from data, a template loop or a composed / computed expression, not from the
    route's own template."""
    edit = edit or {}
    return edit_kind(edit) in DATA_DRIVEN_EDIT_KINDS or bool(edit.get('template') or edit.get('composed_from')) \
        or edit_kind(edit) == EDIT_KIND_COMPUTED


def heading_records(page):
    rows = []
    for h in page_field_accessors.headings(page):
        rows.append({'level': h.get('level'), 'text': page_field_accessors.whitespace_collapsed_text_or_none(h.get('text')),
                     'edit': h.get('edit'), 'method': field_method(h), 'confidence': field_confidence(h),
                     'in_main': h.get('section') not in ('header', 'nav', 'footer', 'aside'),
                     'data_driven': heading_is_data_driven(field_edit(h)),
                     'visible': h.get('visible') if isinstance(h.get('visible'), bool) else None,
                     'section': h.get('section')})
    return rows


def sections_with_flags(page):
    sections = page_field_accessors.current_sections(page)
    for s in sections:
        kinds = [edit_kind(b.get('edit')) for b in s['blocks']]
        data = sum(1 for k in kinds if k in DATA_DRIVEN_EDIT_KINDS)
        s['data_driven'] = bool(kinds) and data >= max(1, len(kinds) / 2)
    return sections
