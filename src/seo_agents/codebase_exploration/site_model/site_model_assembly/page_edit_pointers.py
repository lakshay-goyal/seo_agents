"""Walk every EDIT on one page record: (JSON pointer, item, value key, edit key) for head, headings, content, links, images."""

from __future__ import annotations


def page_edits(page):
    """Every (pointer, item, value_key, edit_key) that carries an EDIT on one page record."""
    head = page['head']
    for key in ('title', 'description', 'canonical', 'robots', 'lang', 'viewport', 'keywords'):
        if isinstance(head.get(key), dict):
            yield f'/head/{key}', head[key], 'value', 'edit'
    for group in ('og', 'twitter'):
        for key, item in (head.get(group) or {}).items():
            if isinstance(item, dict):
                yield f'/head/{group}/{key}', item, 'value', 'edit'
    if head.get('add_target'):
        yield '/head/add_target', head, None, 'add_target'
    for index, entry in enumerate(head.get('hreflang') or []):
        yield f'/head/hreflang/{index}', entry, 'href', 'edit'
    for index, entry in enumerate(head.get('json_ld') or []):
        yield f'/head/json_ld/{index}', entry, None, 'edit'
    for index, heading in enumerate(page['headings']):
        yield f'/headings/{index}', heading, 'text', 'edit'
    for index, block in enumerate(page['content'].get('blocks') or []):
        yield f'/content/blocks/{index}', block, 'text', 'edit'
    for index, link in enumerate(page['links']['out']):
        yield f'/links/out/{index}', link, 'href', 'edit'
        yield f'/links/out/{index}/anchor', link, 'anchor', 'anchor_edit'
    for index, image in enumerate(page['images']):
        yield f'/images/{index}', image, 'src', 'edit'
        yield f'/images/{index}/alt', image, 'alt', 'alt_edit'
