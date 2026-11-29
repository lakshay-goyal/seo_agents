"""Typed content blocks -> semantic HTML (escaped; only inline <a>, <strong>, <em>, <code> survive).

Each block tag has its own renderer in BLOCK_HTML_RENDERER_BY_TAG (any other tag renders as a paragraph);
render_block_html() renders one block, render_section_html() one <section> of blocks, and page_from_changes() builds
the review-aid page from a change list.
"""

from __future__ import annotations

import html
import json
import re

VIDEO_SRC = re.compile(r'\.(?:mp4|webm|mov|m4v|ogv)(?:[?#].*)?$', re.I)
INLINE = re.compile(r'&lt;(/?)(strong|em|code)&gt;|&lt;a href=&quot;([^&"]+)&quot;\s*&gt;|&lt;/a&gt;')


def escaped_html_keeping_inline_tags(text):
    """HTML-escape text but keep its inline <strong>/<em>/<code> and <a href> tags."""
    escaped = html.escape(text or '', quote=True)

    def restore(match):
        if match.group(2):
            return '<' + match.group(1) + match.group(2) + '>'
        if match.group(3):
            return '<a href="' + match.group(3) + '">'
        return '</a>'
    return INLINE.sub(restore, escaped)


def _list_html(b, tag, indent):
    items = ''.join(f'{indent}  <li>{escaped_html_keeping_inline_tags(i)}</li>\n' for i in b.get('items') or [])
    return f'{indent}<{tag}>\n{items}{indent}</{tag}>\n'


def _table_html(b, tag, indent):
    caption = f'{indent}  <caption>{escaped_html_keeping_inline_tags(b["caption"])}</caption>\n' if b.get('caption') else ''
    head = ''.join(f'<th scope="col">{escaped_html_keeping_inline_tags(h)}</th>' for h in b.get('header') or [])
    rows = ''.join(f'{indent}    <tr>' + ''.join(f'<td>{escaped_html_keeping_inline_tags(c)}</td>' for c in r) + '</tr>\n' for r in b.get('rows') or [])
    return (f'{indent}<table>\n{caption}{indent}  <thead><tr>{head}</tr></thead>\n'
            f'{indent}  <tbody>\n{rows}{indent}  </tbody>\n{indent}</table>\n')


def _definition_list_html(b, tag, indent):
    items = ''.join(f'{indent}  <dt>{escaped_html_keeping_inline_tags(i.get("term"))}</dt><dd>{escaped_html_keeping_inline_tags(i.get("definition"))}</dd>\n'
                    for i in b.get('items') or [])
    return f'{indent}<dl>\n{items}{indent}</dl>\n'


def _figure_html(b, tag, indent):
    caption = f'\n{indent}  <figcaption>{escaped_html_keeping_inline_tags(b["caption"])}</figcaption>' if b.get('caption') else ''
    if VIDEO_SRC.search(b.get('src') or ''):  # an existing video asset (never invented)
        return (f'{indent}<figure>\n{indent}  <video src="{html.escape(b.get("src") or "")}" controls preload="none" '
                f'aria-label="{html.escape(b.get("alt") or "")}"></video>{caption}\n{indent}</figure>\n')
    dims = ''
    if b.get('width') and b.get('height'):
        dims = f' width="{int(b["width"])}" height="{int(b["height"])}"'
    return (f'{indent}<figure>\n{indent}  <img src="{html.escape(b.get("src") or "")}" '
            f'alt="{html.escape(b.get("alt") or "")}"{dims} loading="lazy" decoding="async">{caption}\n{indent}</figure>\n')


def _blockquote_html(b, tag, indent):
    cite = f'\n{indent}  <cite>{escaped_html_keeping_inline_tags(b["cite"])}</cite>' if b.get('cite') else ''
    return f'{indent}<blockquote>\n{indent}  <p>{escaped_html_keeping_inline_tags(b.get("text"))}</p>{cite}\n{indent}</blockquote>\n'


def _subheading_html(b, tag, indent):
    return f'{indent}<{tag}>{escaped_html_keeping_inline_tags(b.get("text"))}</{tag}>\n'


def _paragraph_html(b, tag, indent):
    """Every other tag (p, section, ...): a paragraph of the block's text."""
    return f'{indent}<p>{escaped_html_keeping_inline_tags(b.get("text"))}</p>\n'


# One HTML renderer per content block tag; any other tag renders as a paragraph (_paragraph_html).
BLOCK_HTML_RENDERER_BY_TAG = {
    'ul': _list_html,
    'ol': _list_html,
    'table': _table_html,
    'dl': _definition_list_html,
    'figure': _figure_html,
    'blockquote': _blockquote_html,
    'h3': _subheading_html,
    'h4': _subheading_html,
}


def render_block_html(b, indent='  '):
    """One typed content block -> its HTML (renderer chosen by tag in BLOCK_HTML_RENDERER_BY_TAG, default paragraph)."""
    tag = b.get('tag')
    render = BLOCK_HTML_RENDERER_BY_TAG.get(tag, _paragraph_html)
    return render(b, tag, indent)


def render_section_html(heading, level, blocks, indent=''):
    """A <section> with its slugged, labelled heading and its rendered blocks."""
    slug = re.sub(r'[^a-z0-9]+', '-', (heading or '').lower()).strip('-')[:60]
    body = ''.join(render_block_html(b, indent + '  ') for b in blocks)
    return f'{indent}<section aria-labelledby="{slug}">\n{indent}  <h{level} id="{slug}">{escaped_html_keeping_inline_tags(heading)}</h{level}>\n{body}{indent}</section>\n'


def faq(items):
    rows = ''.join(f'  <h3>{escaped_html_keeping_inline_tags(i["question"])}</h3>\n  <p>{escaped_html_keeping_inline_tags(i["answer"])}</p>\n' for i in items)
    return f'<section aria-labelledby="faq">\n  <h2 id="faq">Frequently asked questions</h2>\n{rows}</section>\n'


def json_ld_script_tag(data):
    # `</` (e.g. "</script>" inside a FAQ answer) would end the script element early: escape it, JSON stays equal.
    """<script type="application/ld+json"> element with `</` and `<!--` escaped so it cannot end early."""
    body = json.dumps(data, indent=2, ensure_ascii=False).replace('</', '<\\/').replace('<!--', '<\\u0021--')
    return '<script type="application/ld+json">\n' + body + '\n</script>\n'


def head_tags(tags):
    out = []
    for name, content in tags:
        attr = 'property' if name.startswith('og:') else 'name'
        out.append(f'<meta {attr}="{html.escape(name)}" content="{html.escape(content or "")}">')
    return '\n'.join(out)


def page_from_changes(changes, ctx):
    """Review aid built ONLY from the change list (so it can never disagree with it). Not directly applicable: apply
    changes[] individually at their targets."""
    by_field = {}
    for change in changes:
        by_field.setdefault(change['field'], []).append(change)

    def first(field):
        return (by_field.get(field) or [None])[0]

    status = lambda c: f' data-status="{html.escape(c["status"])}" data-change="{html.escape(c["id"])}"'  # noqa: E731
    parts = ['<!-- REVIEW AID ONLY - not directly applicable. Generated from changes[] by seo_agents.seo_optimization; each element '
             'carries data-change=<id>; apply the changes individually at their targets. -->\n']
    head_bits = [c for c in changes if c['field'].startswith(('head.', 'technical.canonical')) and c.get('html')]
    if head_bits:
        parts.append('<!-- head -->\n')
        for c in head_bits:
            parts.append(f'<!-- {c["id"]} {c["status"]}{" depends_on " + ",".join(c["depends_on"]) if c["depends_on"] else ""} -->\n'
                         + c['html'].rstrip() + '\n')
    parts.append('<main>\n<article>\n<header>\n')
    h1 = first('headings.h1')
    if h1:
        parts.append(f'  <h1{status(h1)}>{escaped_html_keeping_inline_tags(h1["value"])}</h1>\n')
    answer = first('content.direct_answer')
    if answer:
        parts.append(f'  <p class="lead"{status(answer)}>{escaped_html_keeping_inline_tags(answer["value"])}</p>\n')
    parts.append('</header>\n')
    for field in sorted(f for f in by_field if f.startswith('content.section[')):
        c = first(field)
        value = c['value'] or {}
        parts.append(f'<!-- {c["id"]} {c["op"]} {c["status"]} -->\n' + render_section_html(value.get('heading'), value.get('level', 2), value.get('blocks') or []))
    cta = first('content.cta')
    if cta and isinstance(cta.get('value'), dict):
        parts.append(f'<!-- {cta["id"]} {cta["status"]} -->\n<p class="next-step"{status(cta)}>'
                     f'<a href="{html.escape(cta["value"].get("href") or "")}">{escaped_html_keeping_inline_tags(cta["value"].get("text"))}</a></p>\n')
    faq_change = first('content.faq')
    if faq_change:
        parts.append(f'<!-- {faq_change["id"]} {faq_change["status"]} -->\n' + faq(faq_change['value']))
    parts.append('</article>\n</main>\n')
    return ''.join(parts)


class ExpectedPagePreviewRenderer:
    """Tool: render the expected page (head tags, JSON-LD, sections, FAQ) from a change list."""

    escaped_html_keeping_inline_tags = staticmethod(escaped_html_keeping_inline_tags)
    render_block_html = staticmethod(render_block_html)
    render_section_html = staticmethod(render_section_html)
    faq = staticmethod(faq)
    json_ld_script_tag = staticmethod(json_ld_script_tag)
    head_tags = staticmethod(head_tags)
    page_from_changes = staticmethod(page_from_changes)
