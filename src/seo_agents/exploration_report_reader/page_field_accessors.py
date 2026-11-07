"""Small readers for one page record of the site model: field values, head tags, headings, blocks, links, images.

Every function takes a page record (a dict from site_model/pages/*.json) and returns plain values; nothing here
needs the whole ExplorationReports (see exploration_report_lookups.py for that).
"""

from __future__ import annotations

import re

SKIP_KEYS = {'el', 'file', 'line', 'col', 'via', 'method', 'confidence', 'edit', 'anchor_edit', 'alt_edit', 'kind',
             'inputs_sha256', 'snapshot_sha256', 'pointer', 'template', 'composition', 'discovered_by', 'add_target',
             'section', 'path', 'id', 'selector', 'sha256', 'content_sha256'}


def field_value(field_):
    if isinstance(field_, dict):
        return field_.get('value')
    return field_


def field_edit_reference(field_, fallback=None):
    """Edit reference for a FIELD (where the change must be made), or the add target when absent."""
    if isinstance(field_, dict) and field_.get('edit'):
        ref = {'edit': field_['edit'], 'method': field_.get('method'), 'confidence': field_.get('confidence')}
        if field_.get('lens_agreement') is not None:
            ref['lens_agreement'] = field_['lens_agreement']
        return ref
    if fallback:
        return {'edit': fallback, 'method': 'add', 'confidence': None}
    return None


def whitespace_collapsed_text_or_none(text):
    """Whitespace collapsed and trimmed; None for non-strings and empty results."""
    if not isinstance(text, str):
        return None
    text = re.sub(r'\s+', ' ', text).strip()
    return text or None


def head_field(page, key):
    return (page.get('head') or {}).get(key)


def page_title(page):
    return whitespace_collapsed_text_or_none(field_value(head_field(page, 'title')))


def page_description(page):
    return whitespace_collapsed_text_or_none(field_value(head_field(page, 'description')))


def headings(page):
    return [h for h in page.get('headings') or [] if isinstance(h, dict)]


def heading_texts(page):
    return [{'level': h.get('level'), 'text': whitespace_collapsed_text_or_none(h.get('text'))} for h in headings(page) if whitespace_collapsed_text_or_none(h.get('text'))]


def blocks(page):
    return [b for b in (page.get('content') or {}).get('blocks') or [] if isinstance(b, dict)]


def copy_text(page, limit=1800):
    """Visible copy in document order (headings + text blocks), capped by words."""
    parts, total = [], 0
    for item in document_order(page):
        text = whitespace_collapsed_text_or_none(item.get('text'))
        if not text:
            continue
        words = len(text.split())
        if total + words > limit:
            break
        parts.append(text)
        total += words
    return parts


def edit_location_sort_key(item):
    """Sort key (file, line, col) of an item's source edit location; missing parts sort first."""
    edit = item.get('edit') or {}
    return (str(edit.get('file') or ''), int(edit.get('line') or 0), int(edit.get('col') or 0))


HEADING_TAGS = {'h1': 1, 'h2': 2, 'h3': 3, 'h4': 4, 'h5': 5, 'h6': 6}


def document_order(page):
    """Headings + blocks in reading order. Rendered block lists already interleave headings."""
    content = blocks(page)
    if any(b.get('tag') in HEADING_TAGS for b in content):
        known = {(h.get('level'), whitespace_collapsed_text_or_none(h.get('text'))): h for h in headings(page)}
        ordered = []
        for b in content:
            if b.get('tag') in HEADING_TAGS:
                level = HEADING_TAGS[b['tag']]
                source = known.get((level, whitespace_collapsed_text_or_none(b.get('text')))) or {}
                ordered.append({'type': 'heading', 'level': level, 'text': b.get('text'),
                                'edit': source.get('edit') or b.get('edit')})
            else:
                ordered.append({'type': 'block', **b})
        return ordered
    items = [{'type': 'heading', **h} for h in headings(page)] + [{'type': 'block', **b} for b in content]
    if all(not (i.get('edit') or {}).get('line') for i in items):
        return items
    return sorted(items, key=edit_location_sort_key)


def current_sections(page):
    """Group current blocks under the heading that precedes them (approximate document order)."""
    sections, current = [], {'heading': None, 'level': None, 'edit': None, 'blocks': []}
    for item in document_order(page):
        if item['type'] == 'heading':
            if current['heading'] or current['blocks']:
                sections.append(current)
            current = {'heading': whitespace_collapsed_text_or_none(item.get('text')), 'level': item.get('level'), 'edit': item.get('edit'), 'blocks': []}
        elif whitespace_collapsed_text_or_none(item.get('text')):
            current['blocks'].append({'tag': item.get('tag'), 'text': whitespace_collapsed_text_or_none(item.get('text')), 'edit': item.get('edit')})
    if current['heading'] or current['blocks']:
        sections.append(current)
    return sections


def images(page):
    return [i for i in page.get('images') or [] if isinstance(i, dict)]


def links_out(page):
    return [l for l in (page.get('links') or {}).get('out') or [] if isinstance(l, dict)]


def flatten_strings(obj, out=None, depth=0):
    """Every human string in a JSON value (skips locators/metadata keys)."""
    out = [] if out is None else out
    if depth > 12:
        return out
    if isinstance(obj, dict):
        for key, item in obj.items():
            if key in SKIP_KEYS:
                continue
            flatten_strings(item, out, depth + 1)
    elif isinstance(obj, list):
        for item in obj:
            flatten_strings(item, out, depth + 1)
    elif isinstance(obj, str):
        text = whitespace_collapsed_text_or_none(obj)
        if text and len(text) > 1:
            out.append(text)
    elif isinstance(obj, (int, float)) and not isinstance(obj, bool):
        out.append(str(obj))
    return out


def visible_strings(page):
    """Grounding corpus for one page: served/visible text and data values only (audit §10: no JSX snippets, byte
    counts, HTTP codes or file paths)."""
    out = []
    head_ = page.get('head') or {}
    for key in ('title', 'description'):
        text = whitespace_collapsed_text_or_none(field_value(head_.get(key)))
        if text:
            out.append(text)
    for group in ('og', 'twitter'):
        for item in (head_.get(group) or {}).values():
            text = whitespace_collapsed_text_or_none(field_value(item))
            if text and not text.startswith('http'):
                out.append(text)
    for h in headings(page):
        if whitespace_collapsed_text_or_none(h.get('text')):
            out.append(whitespace_collapsed_text_or_none(h['text']))
    for b in blocks(page):
        if whitespace_collapsed_text_or_none(b.get('text')):
            out.append(whitespace_collapsed_text_or_none(b['text']))
    for link in links_out(page):
        if link.get('visible') is False:
            continue
        for key in ('anchor', 'aria_label', 'img_alt', 'title'):
            if whitespace_collapsed_text_or_none(link.get(key)):
                out.append(whitespace_collapsed_text_or_none(link[key]))
    for image in images(page):
        if whitespace_collapsed_text_or_none(image.get('alt')):
            out.append(whitespace_collapsed_text_or_none(image['alt']))
        if whitespace_collapsed_text_or_none(image.get('caption')):
            out.append(whitespace_collapsed_text_or_none(image['caption']))
    for item in page.get('data_values') or []:  # optional: data JSON values backing the page (exploration shards)
        if isinstance(item, str) and whitespace_collapsed_text_or_none(item):
            out.append(whitespace_collapsed_text_or_none(item))
    for row in page.get('structured_data') or []:
        if isinstance(row, dict):
            for key in ('name', 'headline', 'description', 'jobTitle'):
                if isinstance(row.get(key), str):
                    out.append(whitespace_collapsed_text_or_none(row[key]))
    return [t for t in out if t]


IMAGE_EXT = re.compile(r'\.(?:png|jpe?g|webp|avif|gif|svg)$', re.I)
VIDEO_EXT = re.compile(r'\.(?:mp4|webm|mov|m4v|ogv)$', re.I)


def page_video_rows(page):
    """Videos the exploration recorded for a page (`videos` or `media` rows with a src), if any."""
    rows = [v for v in (page.get('videos') or []) if isinstance(v, dict)]
    rows += [v for v in (page.get('media') or []) if isinstance(v, dict) and (v.get('type') == 'video' or VIDEO_EXT.search(str(v.get('src') or '')))]
    return [v for v in rows if isinstance(v.get('src'), str) and v['src']]
