"""Build the EDIT REFERENCE of an element-index record: where its value is changed in the source.

An edit reference is `{kind, file, line, col, ...}` plus the exact value span and the loop / shared scope when the
element index has them (the full shape is described in shared/exploration_contract/page_field_record.py; the field
record that carries it is built there by field_record()).
"""

from __future__ import annotations


SPAN_KEYS = ('line', 'col', 'end_line', 'end_col')
SCOPE_KEYS = ('in_loop', 'template_n', 'data_source', 'shared', 'used_by')


def edit_of(element, kind='literal', **extra):
    """Edit location for an element value, with the exact value span when the IR has one.

    - attribute values (`attr=`) point at the attribute's value characters, or at the constant that
      supplies them (`const`), not at the tag;
    - literal text points at the contiguous text run (`text_span`); text split by child elements or
      expressions gets `contiguous: false` + `segments` so an editor never searches for a string that
      does not exist in the source;
    - loop/shared context (`in_loop`, `template_n`, `data_source`, `shared`, `used_by`) is copied so the
      consumer can tell a per-instance edit from a template-wide or site-wide one.
    """
    edit = {'kind': kind, 'file': element['file'], 'line': element['line'], 'col': element.get('col', 0)}
    attr = extra.get('attr')
    value = (element.get('attrs') or {}).get(attr) if attr else None
    if value and kind != 'add' and 'line' in value:
        const = value.get('const')
        if const:
            edit.update(file=const['file'], pointer=const['pointer'], via='const ' + const['name'])
        edit.update({k: value[k] for k in SPAN_KEYS if k in value})
    elif not attr and (kind == 'literal' or extra.get('prop') == 'children') and element.get('text_literal'):
        if element.get('contiguous') and element.get('text_span'):
            edit.update(element['text_span'])
        elif element.get('contiguous') is False:
            edit['contiguous'] = False
            edit['segments'] = element.get('segments', [])
    for key in SCOPE_KEYS:
        if element.get(key) is not None and key not in extra:
            edit[key] = element[key]
    edit.update(extra)
    return edit


def instance_edit(instance, element, via='loop instance'):
    """Edit for one rendered instance of a looped template: the data row (JSON pointer / array literal)."""
    edit = {k: instance[k] for k in ('kind', 'file', 'line', 'col', 'end_line', 'end_col', 'pointer') if instance.get(k) is not None}
    edit.update(in_loop=True, via=via, template={'file': element['file'], 'line': element['line'], 'col': element.get('col', 0)})
    for key in ('template_n', 'data_source'):
        if element.get(key) is not None:
            edit[key] = element[key]
    return edit
