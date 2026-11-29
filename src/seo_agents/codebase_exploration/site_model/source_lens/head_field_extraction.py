"""Extract a page's head fields (title, description, canonical, robots, og/twitter, hreflang, JSON-LD) from source.

Head elements, JS metadata APIs and front matter all offer values; the most specific declaration wins
(page subtree beats shared layouts, later beats earlier), and a missing title/description gets an add location.
Head elements are read through HEAD_ELEMENT_RULES_IN_PRIORITY_ORDER (title, meta, link, html lang, JSON-LD script:
the first rule that matches an element offers its value; other elements offer nothing).
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
import re

from seo_agents.codebase_exploration.site_model.source_lens.edit_insertion_points import add_location
from seo_agents.codebase_exploration.site_model.source_lens.element_tree_queries import ancestor_tag, literal_attr
from seo_agents.codebase_exploration.site_model.source_lens.js_metadata_literal_parser import metadata_objects
from seo_agents.codebase_exploration.site_model.source_lens.metadata_api_application import apply_metadata
from seo_agents.codebase_exploration.site_model.source_lens.element_edit_references import edit_of
from seo_agents.shared.exploration_contract.page_field_record import field_record
from seo_agents.shared.workflow_support.ordered_rule_chain import first_matching_rule


def _offer_title(element, ctx, resolver, head, offer):
    offer('title', resolver.text_field(element), element)


def _offer_meta(element, ctx, resolver, head, offer):
    name = (literal_attr(element, 'name') or literal_attr(element, 'property') or '')
    if not isinstance(name, str):
        return
    name = name.lower()
    content = resolver.attr_field(element, 'content')
    if name in {'description', 'robots', 'viewport', 'keywords'}:
        offer(name, content, element)
    elif name.startswith('og:'):
        offer('og:' + name[3:], content, element)
    elif name.startswith('twitter:'):
        offer('twitter:' + name[8:], content, element)


def _offer_link(element, ctx, resolver, head, offer):
    rel = literal_attr(element, 'rel')
    if isinstance(rel, str) and 'canonical' in rel.lower().split():
        offer('canonical', resolver.attr_field(element, 'href'), element)
    elif isinstance(rel, str) and 'alternate' in rel.lower() and element['attrs'].get('hreflang'):
        href = resolver.attr_field(element, 'href')
        head['hreflang'].append({'hreflang': literal_attr(element, 'hreflang'), 'href': href['value'], 'edit': href['edit']})


def _offer_lang(element, ctx, resolver, head, offer):
    offer('lang', resolver.attr_field(element, 'lang'), element)


def _record_json_ld(element, ctx, resolver, head, offer):
    raw = element.get('raw_text') or ''
    types = sorted(set(re.findall(r'''["']@type["']\s*:\s*["'](\w+)["']''', raw)))
    head['json_ld'].append({'types': types, 'templated': bool(re.search(r'\{\{|\{%|<\?', raw)),
                            'edit': edit_of(element, 'literal' if raw and not re.search(r'\{\{|\{%|<\?', raw) else 'computed')})


@dataclass(frozen=True)
class HeadElementRule:
    """One head element kind in source: when it applies and which head field(s) it offers.

    matches(element, tag, ctx) -> truthy for this kind (tag = the lower-cased element tag);
    apply(element, ctx, resolver, head, offer) offers values / appends hreflang and JSON-LD records."""

    name: str
    matches: Callable[[dict, str, object], object]
    apply: Callable[[dict, object, object, dict, Callable], None]


HEAD_ELEMENT_RULES_IN_PRIORITY_ORDER = (
    HeadElementRule('<title> outside <svg>',
                    matches=lambda element, tag, ctx: tag == 'title' and not ancestor_tag(ctx, element, {'svg'}),
                    apply=_offer_title),
    HeadElementRule('<meta> (description, robots, viewport, keywords, og:*, twitter:*)',
                    matches=lambda element, tag, ctx: tag == 'meta', apply=_offer_meta),
    HeadElementRule('<link> (canonical, alternate hreflang)', matches=lambda element, tag, ctx: tag == 'link',
                    apply=_offer_link),
    HeadElementRule('<html lang>', matches=lambda element, tag, ctx: tag == 'html' and element['attrs'].get('lang'),
                    apply=_offer_lang),
    HeadElementRule('<script type=application/ld+json>',
                    matches=lambda element, tag, ctx: tag == 'script' and (literal_attr(element, 'type') or '') == 'application/ld+json',
                    apply=_record_json_ld),
)


def head_fields(ctx, page, resolver, elements, in_head, front):
    head = {'title': field_record(), 'description': field_record(), 'canonical': field_record(), 'robots': field_record(), 'lang': field_record(),
            'viewport': field_record(), 'og': {}, 'twitter': {}, 'hreflang': [], 'json_ld': [], 'keywords': field_record()}
    best = {}

    def offer(key, value, element=None):
        """Keep the most specific declaration: page subtree beats shared layouts; later beats earlier."""
        rank = resolver.rank(element) if element is not None else 2
        if value is None or (value['value'] is None and value['edit'] is None):
            return
        current = best.get(key)
        if current is None or rank >= current[0]:
            best[key] = (rank, value)
    for element in elements:
        tag = element['tag'].lower()
        rule = first_matching_rule(HEAD_ELEMENT_RULES_IN_PRIORITY_ORDER, element, tag, ctx)
        if rule:
            rule.apply(element, ctx, resolver, head, offer)
    # JS metadata APIs, layouts first so page declarations override.
    template_obj = {}
    for file in resolver.composition:
        source = ctx.files.get(file, '')
        for api, obj, offset in metadata_objects(file, source, ctx._meta_cache):
            rank = 2 if file in resolver.page_files else 1
            apply_metadata(api, obj, offset, file, rank, offer, template_obj, head)
    if 'title' in best and template_obj.get('template') and best['title'][0] == 2 and best['title'][1]['value']:
        rank, value = best['title']
        pattern, source_edit = template_obj['template']
        if '%s' in pattern and not template_obj.get('absolute'):
            best['title'] = (rank, value | {'value': pattern.replace('%s', value['value']), 'via_template': {'pattern': pattern, **source_edit}})
    elif 'title' not in best and template_obj.get('default'):
        best['title'] = (1, template_obj['default'])
    # Markdown/content pages: front matter supplies title/description to layouts.
    for key in ('title', 'description'):
        if key in front and (key not in best or best[key][1]['value'] is None or best[key][1]['edit']['kind'] == 'markdown'):
            value, line = front[key]
            composite = best.get(key, (0, None))[1]
            edit = {'kind': 'markdown', 'file': page['template'], 'line': line, 'pointer': '/' + key}
            if composite and composite.get('edit', {}).get('kind') == 'markdown':
                best[key] = (2, composite)
            elif key not in best:
                best[key] = (2, field_record(value, 'front-matter', edit, 0.7, note='front matter value; the layout may decorate it'))
    for key, (_, value) in best.items():
        if ':' in key:
            group, name = key.split(':', 1)
            head[group][name] = value
        else:
            head[key] = value
    head['add_target'] = add_location(ctx, page, resolver)  # where to add any missing head tag (og:*, canonical, ...)
    if head['description']['value'] is None and head['description']['edit'] is None:
        head['description'] = field_record(None, 'none', add_location(ctx, page, resolver), 0.6)
    if head['title']['value'] is None and head['title']['edit'] is None:
        head['title'] = field_record(None, 'none', add_location(ctx, page, resolver), 0.6)
    return head
