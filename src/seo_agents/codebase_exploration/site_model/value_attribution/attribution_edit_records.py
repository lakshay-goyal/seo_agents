"""Build the edit records attribution emits: element edits, the edit kind of a data record, and `data-src` hint parsing."""

from __future__ import annotations

import re

EDIT_EXTRAS = ('end_line', 'end_col', 'in_loop', 'template_n', 'data_source', 'scope', 'shared', 'shared_by')


def element_edit(element, kind='literal', **extra):
    """Edit for an element-index record, carrying spans/scope extras when present."""
    edit = {'kind': kind, 'file': element['file'], 'line': element['line'], 'col': element.get('col', 0)}
    edit.update({k: element[k] for k in EDIT_EXTRAS if element.get(k) not in (None, '', [], False)})
    edit.update(extra)
    return edit


def parse_src_hint(hint):
    """`file:line[:col]` from data-src instrumentation -> (file, line, col) or None."""
    if not hint or not isinstance(hint, str):
        return None
    match = re.match(r'^(.+?):(\d+)(?::(\d+))?$', hint.strip())
    if not match:
        return None
    return match.group(1).lstrip('./'), int(match.group(2)), int(match.group(3)) if match.group(3) else None


def data_kind(record):
    if record.get('edit_kind'):  # element-index `const` records (same-file JS constants) are literals
        return record['edit_kind']
    suffix = record['file'].rsplit('.', 1)[-1].lower()
    if record.get('kind') == 'front-matter' or suffix in {'md', 'mdx', 'markdown'}:
        return 'markdown'
    return {'json': 'json', 'yml': 'yaml', 'yaml': 'yaml', 'toml': 'toml', 'po': 'i18n'}.get(suffix, 'json')
