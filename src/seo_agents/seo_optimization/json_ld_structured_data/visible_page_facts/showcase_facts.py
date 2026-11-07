"""ItemList showcase facts: the projects / products a page features under one H2, each with text and an image."""

from __future__ import annotations

import re

from seo_agents.seo_optimization.json_ld_structured_data.json_ld_vocabulary import lowercase_unicode_words_without_tags, plain_text
from seo_agents.seo_optimization.json_ld_structured_data.visible_page_facts.image_and_video_facts import page_images
from seo_agents.seo_optimization.json_ld_structured_data.visible_page_facts.page_text_facts import clean_label

SHOWCASE_HEADING = re.compile(r'(?i)\b(projects?|products?|apps?|portfolio|work|case stud|solutions?|tools?|services?)\b')


NOT_SHOWCASE = re.compile(r'(?i)\b(experience|career|employment|education|skills?|jobs?|hiring|team|testimonials?)\b')


def showcase(ctx, *, limit=30):
    """Items a page features under a Projects/Products-style H2: each H3 below it with its first paragraph and an
    image whose alt/src names it (each image used once). {name: <H2>, items: [{name, description, image}]} or None."""
    sections, items, active, title, used = ctx.get('sections') or [], [], False, None, set()
    for s in sections:
        level, heading = s.get('level') or 0, s.get('heading') or ''
        if level <= 2:
            if items:
                break
            active = level == 2 and bool(SHOWCASE_HEADING.search(heading)) and not NOT_SHOWCASE.search(heading)
            title = clean_label(heading) if active else None
            continue
        if not active or level != 3 or not heading:
            continue
        name = clean_label(heading)
        text = next((plain_text(b['text']) for b in s.get('blocks') or [] if b.get('tag') in ('p', 'div', 'dd') and b.get('text')), None)
        key = lowercase_unicode_words_without_tags(re.split(r'\s+[-–—:]\s+', name)[0])
        image = next((i for i in page_images(ctx, min_pixels=0) if i['url'] not in used and key and
                      (key in lowercase_unicode_words_without_tags(i.get('alt') or '') or key.replace(' ', '') in lowercase_unicode_words_without_tags(i['url']).replace(' ', ''))), None)
        if image:
            used.add(image['url'])
        items.append({'name': name, 'description': text, 'image': image['url'] if image else None})
    return {'name': title, 'items': items[:limit]} if len(items) >= 2 else None
