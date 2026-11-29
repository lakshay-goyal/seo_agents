"""Answer small questions about element-index records: a literal attribute value, an ancestor tag, inside a tag."""

from __future__ import annotations


def inside_tag(ctx, element, tag, composition):
    """True when `element` renders inside <tag>, following parents and then component call sites."""
    seen = set()
    current = element
    while current is not None and current['id'] not in seen:
        seen.add(current['id'])
        if current['tag'].lower() == tag and current is not element:
            return True
        parent = ctx.by_id.get(current.get('parent') or '')
        if parent is None:
            usage = next((u for u in ctx.usages.get(current['file'], []) if u['file'] in composition), None)
            parent = usage
        current = parent
    return False


def ancestor_tag(ctx, element, tags):
    parent = ctx.by_id.get(element.get('parent') or '')
    while parent is not None:
        if parent['tag'].lower() in tags:
            return True
        parent = ctx.by_id.get(parent.get('parent') or '')
    return False


def literal_attr(element, name):
    value = element['attrs'].get(name)
    if value is None:
        return None
    return value.get('literal', True if value.get('flag') else None)
