"""Writer-facing views of a built page context: page_brief (the page without locators) and numbered_page_facts."""

from __future__ import annotations


def page_brief(ctx, *, copy_words=900):
    """The page as the writer sees it (no locators)."""
    copy, total = [], 0
    for text in ctx['copy']:
        total += len(text.split())
        if total > copy_words:
            break
        copy.append(text)
    return {
        'url': ctx['url'], 'lang': ctx['lang'], 'title': ctx['title'], 'description': ctx['description'],
        'headings': ctx['headings'], 'copy': copy,
        'images': [{'src': i.get('src'), 'alt': i.get('alt')} for i in ctx['images']],
        'links': [{'href': l.get('href'), 'anchor': l['accessible_name']} for l in ctx['links'] if l.get('href') and l['renders']],
    }


def numbered_page_facts(ctx):
    """Verifiable facts with ids (so the page plan can assign each fact to exactly one slot)."""
    rows = [t for t in [ctx['title'], ctx['description']] if t] + list(ctx['copy'])
    rows += [f"{l['anchor']} -> {l['href']}" for l in ctx['external_links'] if l.get('anchor')]
    rows += [f"contact/resource link: {l['href']}" for l in ctx['links']
             if isinstance(l.get('href'), str) and (l['href'].startswith('mailto:') or l['href'].lower().endswith('.pdf'))]
    rows += [f"image {i.get('src')}: {i.get('alt')}" for i in ctx['images'] if i.get('src') and i.get('alt')]
    seen, out = set(), []
    for row in rows:
        if row not in seen:
            seen.add(row)
            out.append({'id': 'f' + str(len(out) + 1), 'text': row})
    return out
