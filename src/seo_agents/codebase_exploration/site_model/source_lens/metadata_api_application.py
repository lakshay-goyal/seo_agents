"""Apply parsed JS metadata objects (Next metadata, useSeoMeta/useHead, Remix meta, Angular Title/Meta) to the page's head fields."""

from __future__ import annotations

import re

from seo_agents.codebase_exploration.site_model.source_lens.js_metadata_literal_parser import string_at
from seo_agents.codebase_exploration.site_model.source_lens.value_field_records import value_field_record


# Flat metadata keys (Next `metadata`, Nuxt useSeoMeta) -> head field.
FLAT_METADATA_KEY_TO_HEAD_FIELD = {
    'description': 'description', 'keywords': 'keywords', 'ogTitle': 'og:title', 'ogDescription': 'og:description',
    'ogImage': 'og:image', 'ogUrl': 'og:url', 'twitterCard': 'twitter:card', 'twitterTitle': 'twitter:title',
    'twitterDescription': 'twitter:description', 'twitterImage': 'twitter:image', 'robots': 'robots'}


def apply_metadata(api, obj, offset, file, rank, offer, template_obj, head):
    """Offer every head field the metadata value `obj` (passed to `api`) declares; title templates go to template_obj.

    Steps, in order: a meta array; a bare title value; an Angular Meta tag; otherwise an object, read as
    title -> flat keys -> canonical -> openGraph / twitter groups -> robots object -> nested `meta` array."""
    if obj is None:
        return
    if isinstance(obj, list):  # Remix meta / useHead meta arrays
        _apply_meta_array(api, obj, offset, file, rank, offer)
        return
    if not isinstance(obj, dict):
        return
    if '__str__' in obj or '__expr__' in obj:
        _apply_bare_title_value(api, obj, offset, file, rank, offer)
        return
    if api in {'updateTag', 'addTag'}:
        _apply_angular_meta_tag(api, obj, offset, file, rank, offer)
        return
    _apply_title_field(api, obj, offset, file, rank, offer, template_obj)
    _apply_flat_metadata_keys(api, obj, offset, file, rank, offer)
    canonical = string_at(obj, 'alternates', 'canonical')
    if canonical:
        offer_value('canonical', canonical, file, offset, rank, offer, api)
    _apply_social_groups(api, obj, offset, file, rank, offer)
    _apply_robots_object(api, obj, offset, file, offer)
    if isinstance(obj.get('meta'), list):
        apply_metadata(api, obj['meta'], offset, file, rank, offer, template_obj, head)


def _apply_meta_array(api, items, offset, file, rank, offer):
    """Remix meta / useHead meta arrays: [{title}, {name|property, content}, ...]."""
    for item in items:
        if not isinstance(item, dict):
            continue
        if string_at(item, 'title'):
            offer_value('title', string_at(item, 'title'), file, offset, rank, offer, api)
        name = (string_at(item, 'name') or string_at(item, 'property') or {}).get('__str__', '').lower()
        content = string_at(item, 'content')
        if name and content:
            key = name if name in {'description', 'robots', 'keywords'} else ('og:' + name[3:] if name.startswith('og:') else
                  'twitter:' + name[8:] if name.startswith('twitter:') else None)
            if key:
                offer_value(key, content, file, offset, rank, offer, api)


def _apply_bare_title_value(api, value, offset, file, rank, offer):
    """A bare string / expression: Angular Title.setTitle(...) or a computed title function."""
    if api == 'setTitle':
        offer_value('title', value, file, offset, rank, offer, api)
    elif api.startswith('function-'):
        offer('title', value_field_record(None, 'source-expression', {'kind': 'computed', 'file': file, 'line': value['line'] + offset, 'via': api}, 0.3), {'file': file})


def _apply_angular_meta_tag(api, obj, offset, file, rank, offer):
    """Angular Meta.updateTag / addTag({name|property, content})."""
    name = (string_at(obj, 'name') or string_at(obj, 'property') or {}).get('__str__', '').lower()
    if name in {'description', 'robots', 'keywords'} or name.startswith(('og:', 'twitter:')):
        key = name if ':' not in name else name.split(':')[0] + ':' + name.split(':', 1)[1]
        offer_value(key, string_at(obj, 'content'), file, offset, rank, offer, api)


def _apply_title_field(api, obj, offset, file, rank, offer, template_obj):
    """`title` as an object ({template, default, absolute}) or a value; else Nuxt useHead `titleTemplate`."""
    title = obj.get('title')
    if isinstance(title, dict) and title.get('__obj__'):
        if string_at(title, 'template'):
            template_obj['template'] = (string_at(title, 'template').get('__str__', ''),
                                        {'file': file, 'line': title['template']['line'] + offset})
        if string_at(title, 'default'):
            template_obj['default'] = value_field(string_at(title, 'default'), file, offset, api)
        if string_at(title, 'absolute'):
            offer_value('title', string_at(title, 'absolute'), file, offset, rank, offer, api)
            template_obj['absolute'] = True
    elif isinstance(title, dict):
        offer_value('title', title, file, offset, rank, offer, api)
    elif api == 'useHead' and isinstance(obj.get('titleTemplate'), dict) and '__str__' in obj['titleTemplate']:
        template_obj['template'] = (obj['titleTemplate']['__str__'], {'file': file, 'line': obj['titleTemplate']['line'] + offset})


def _apply_flat_metadata_keys(api, obj, offset, file, rank, offer):
    """description, keywords, ogTitle, twitterCard, ... (FLAT_METADATA_KEY_TO_HEAD_FIELD)."""
    for key, target in FLAT_METADATA_KEY_TO_HEAD_FIELD.items():
        if isinstance(obj.get(key), dict) and ('__str__' in obj[key] or '__expr__' in obj[key]):
            offer_value(target, obj[key], file, offset, rank, offer, api)


def _apply_social_groups(api, obj, offset, file, rank, offer):
    """Nested `openGraph` / `twitter` objects: their scalar keys and first image."""
    for group, prefix in (('openGraph', 'og:'), ('twitter', 'twitter:')):
        nested = obj.get(group)
        if isinstance(nested, dict) and nested.get('__obj__'):
            for key in ('title', 'description', 'url', 'type', 'siteName', 'card', 'site', 'creator'):
                if string_at(nested, key):
                    offer_value(prefix + re.sub(r'([A-Z])', r'_\1', key).lower(), string_at(nested, key), file, offset, rank, offer, api)
            images = nested.get('images')
            first = images[0] if isinstance(images, list) and images else images
            if isinstance(first, dict) and ('__str__' in first or string_at(first, 'url')):
                offer_value(prefix + 'image', first if '__str__' in first else string_at(first, 'url'), file, offset, rank, offer, api)


def _apply_robots_object(api, obj, offset, file, offer):
    """Next `robots: {index, follow}` -> one literal robots value."""
    robots = obj.get('robots')
    if isinstance(robots, dict) and robots.get('__obj__'):
        parts = [('index' if v.get('__expr__') == 'true' else 'noindex') if k == 'index' else
                 ('follow' if v.get('__expr__') == 'true' else 'nofollow') if k == 'follow' else None
                 for k, v in robots.items() if isinstance(v, dict) and k in {'index', 'follow'}]
        if any(parts):
            offer('robots', value_field_record(', '.join(p for p in parts if p), 'source-literal', {'kind': 'literal', 'file': file, 'line': robots['line'] + offset, 'via': api}, 0.85), {'file': file})


def value_field(value, file, offset, api):
    if '__str__' in value:
        return value_field_record(value['__str__'], 'source-literal', {'kind': 'literal', 'file': file, 'line': value['line'] + offset,
                                  'col': value.get('col', 0), 'via': api}, 0.95)
    return value_field_record(None, 'source-expression', {'kind': 'computed', 'file': file, 'line': value['line'] + offset, 'via': api + ': ' + value['__expr__'][:120]}, 0.3)


def offer_value(key, value, file, offset, rank, offer, api):
    # A stand-in element carrying only the file lets `offer` rank layout vs page declarations.
    offer(key, value_field(value, file, offset, api), {'file': file})
