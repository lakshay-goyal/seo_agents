"""Check 4 (model, small): image alt text, generic-anchor rewrites and up to three contextual internal links."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
import re

from seo_agents.seo_optimization.change_proposals import change_operations
from seo_agents.seo_optimization.change_proposals import expected_page_preview_renderer
from seo_agents.seo_optimization.content_validation import answer_shape_checks
from seo_agents.seo_optimization.content_validation import keyword_density
from seo_agents.seo_optimization.content_validation import link_and_anchor_checks
from seo_agents.seo_optimization.content_validation import number_grounding
from seo_agents.seo_optimization.content_validation import text_tokenization
from seo_agents.exploration_report_reader.page_field_accessors import whitespace_collapsed_text_or_none
from seo_agents.seo_optimization.content_validation.content_policy import PAGE_CONTENT_LIMITS
from seo_agents.seo_optimization.seo_check_framework.prior_check_result_readers import brand, intent_check_data, plan_of
from seo_agents.seo_optimization.seo_check_framework.check_result_shape import check_result
from seo_agents.seo_optimization.seo_check_framework.base_seo_check import BaseSeoCheck
from seo_agents.shared.workflow_support.ordered_rule_chain import first_matching_rule

# ====================================================================== 4. image alts + anchors + new links (small)
LINKS_SCHEMA = {'type': 'object', 'required': ['alts', 'anchors', 'new_links']}


@dataclass(frozen=True)
class AltQualityRule:
    """One rule: matches(image record) -> truthy when the image's alt text has `status`."""

    status: str
    matches: Callable[[dict], object]


# Each rule may assume the earlier ones did not match (e.g. 'empty' runs only when the alt exists).
ALT_QUALITY_RULES_IN_PRIORITY_ORDER = (
    AltQualityRule('missing', matches=lambda image: image.get('alt_missing') or image.get('alt') is None),
    AltQualityRule('empty', matches=lambda image: not whitespace_collapsed_text_or_none(image.get('alt'))),
    AltQualityRule('generic', matches=lambda image: (answer_shape_checks.WEAK_ALT.match(whitespace_collapsed_text_or_none(image.get('alt')))
                                                     or len(whitespace_collapsed_text_or_none(image.get('alt'))) < 5)),
    AltQualityRule('composed', matches=lambda image: ((image.get('alt_edit') or {}).get('composed_from')
                                                      or (image.get('alt_edit') or {}).get('kind') == 'computed')),
)


def image_alt_quality_status(image):
    """'missing' | 'empty' | 'generic' | 'composed' | 'literal' for an image record's alt text: the first matching
    ALT_QUALITY_RULES_IN_PRIORITY_ORDER rule; no match -> 'literal'."""
    rule = first_matching_rule(ALT_QUALITY_RULES_IN_PRIORITY_ORDER, image)
    return rule.status if rule else 'literal'


def images_needing_alt(ctx):
    """Visible images (one per src) whose alt is missing, generic, composed, or empty above the fold: (id, image, status)."""
    images, seen = [], set()
    for image in ctx['images']:
        if not image.get('src') or image.get('visible') is False or image['src'] in seen:
            continue
        seen.add(image['src'])
        status = image_alt_quality_status(image)
        if status in ('missing', 'generic', 'composed') or (status == 'empty' and image.get('above_fold')):
            images.append((f'img{len(images) + 1}', image, status))
    return images


def links_with_generic_anchors(ctx):
    """Rendered internal links whose anchor is generic ('click here') or a single word in the main content."""
    return [l for l in ctx['links'] if l['renders'] and l.get('href') and l.get('kind') in ('internal', None, 'relative')
            and (l['anchor'].lower() in link_and_anchor_checks.GENERIC_ANCHORS or (l.get('in_main') and len(l['anchor'].split()) <= 1
                                                              and l.get('section') not in ('nav', 'header', 'footer')))]


def media_links_answer_validator(ctx, image_ids, link_ids, candidate_urls, section_ids):
    """The validator for the model answer: ids must be the packet's ids, texts grounded and within the limits."""
    def validate(a):
        answer_shape_checks.require_json_keys(a, 'alts', 'anchors', 'new_links')
        for i, item in enumerate(a['alts']):
            if not isinstance(item, dict) or item.get('id') not in image_ids:
                raise ValueError(f'alts[{i}].id must be one of the image ids')
            if item.get('decorative'):
                item['alt'] = ''
                continue
            item['alt'] = answer_shape_checks.text_length(item.get('alt'), *PAGE_CONTENT_LIMITS['ALT_CHARS'], f'alts[{i}].alt')
            if re.match(r'(?i)(image|picture|photo) of\b', item['alt']):
                raise ValueError(f'alts[{i}].alt must not start with "image of"')
            number_grounding.require_numbers_grounded(item['alt'], ctx['corpus'], f'alts[{i}].alt')
            keyword_density.keeps_client_terms(item['alt'], ctx['corpus'], f'alts[{i}].alt')
        for i, item in enumerate(a['anchors']):
            if not isinstance(item, dict) or item.get('id') not in link_ids:
                raise ValueError(f'anchors[{i}].id must be one of the link ids')
            link_and_anchor_checks.check_anchor(item.get('anchor'), f'anchors[{i}].anchor')
            low, high = PAGE_CONTENT_LIMITS['NAV_ANCHOR_WORDS'] if link_ids[item['id']].get('section') in ('nav', 'header', 'footer') else PAGE_CONTENT_LIMITS['ANCHOR_WORDS']
            if not low <= len(text_tokenization.lowercase_words_without_markup(item['anchor'])) <= high:
                raise ValueError(f'anchors[{i}].anchor must be {low}-{high} words')
            number_grounding.require_numbers_grounded(item['anchor'], ctx['corpus'], f'anchors[{i}]')
        if len(a['new_links']) > PAGE_CONTENT_LIMITS['NEW_LINKS'][1]:
            raise ValueError(f'at most {PAGE_CONTENT_LIMITS["NEW_LINKS"][1]} new links')
        for i, n in enumerate(a['new_links']):
            if not isinstance(n, dict) or n.get('href') not in candidate_urls:
                raise ValueError(f'new_links[{i}].href must be one of site_urls')
            link_and_anchor_checks.check_anchor(n.get('anchor'), f'new_links[{i}].anchor')
            if n.get('section_id') not in section_ids:
                raise ValueError(f'new_links[{i}].section_id must be one of the section ids')
        return a
    return validate


def alt_text_changes(ctx, answer_alts, image_ids):
    """images.alt changes: per-item data alts (plus one template edit per template) or literal alt attributes."""
    changes = []
    templates_done = set()
    for item in answer_alts:
        image, status = image_ids[item['id']]
        edit = image.get('alt_edit') or image.get('edit') or {}
        if (edit.get('kind') == 'json' and edit.get('pointer')) or status == 'composed':
            pointer = (edit.get('pointer') or '').rstrip('/')
            if status == 'composed' or not pointer.endswith('/alt'):
                pointer = pointer + '/alt'
            target = change_operations.target_of({**edit, 'pointer': pointer, 'kind': 'json', 'attr': None}, confidence=0.9)
            if target:
                target['scope'] = 'data'
            changes.append(change_operations.make_change(ctx, 'media_links', 'images.alt', image.get('alt'), item['alt'], target=target, op='set_json',
                                           confidence=0.8, rationale='Per-item alt stored with the data item', extra={'src': image['src']}))
            template = edit.get('template')
            if isinstance(template, dict) and template.get('file'):
                key = (template['file'], template.get('line'))
                if key not in templates_done:
                    templates_done.add(key)
                    t_target = change_operations.target_of({**template, 'kind': 'literal', 'attr': 'alt'}, confidence=0.85)
                    if t_target:
                        t_target['scope'] = 'template'
                    changes.append(change_operations.make_change(ctx, 'media_links', 'images.alt_template', 'alt composed from the item title',
                                                   'alt={item.alt} (fallback to the current composed text)', target=t_target,
                                                   op='set_attr', confidence=0.8,
                                                   rationale='One template edit so every rendered item uses its own alt field'))
        else:
            changes.append(change_operations.make_change(ctx, 'media_links', 'images.alt', image.get('alt'), item['alt'],
                                           target=change_operations.target_of(edit, attr='alt', confidence=0.9 if edit.get('kind') == 'literal' else None),
                                           op='set_attr', confidence=0.8, rationale='Descriptive alt text (what the image shows and why)',
                                           extra={'src': image['src']}))
    return changes


def anchor_text_changes(ctx, answer_anchors, link_ids):
    """links.anchor changes for the rewritten anchors that differ from the current text."""
    changes = []
    for item in answer_anchors:
        link = link_ids[item['id']]
        if text_tokenization.lowercase_ascii_words_without_markup(item['anchor']) == text_tokenization.lowercase_ascii_words_without_markup(link['anchor']):
            continue
        edit = link.get('anchor_edit') or link.get('edit')
        changes.append(change_operations.make_change(ctx, 'media_links', 'links.anchor', link['anchor'], item['anchor'],
                                       target=change_operations.target_of(edit, confidence=link.get('confidence')), op='set_text', confidence=0.7,
                                       rationale=item.get('reason') or 'Descriptive anchor text', extra={'href': link['href'], 'link_id': link['id']}))
    return changes


def new_internal_link_changes(ctx, answer_new_links, section_ids):
    """links.new changes: an <a> inserted at the end of the chosen section."""
    changes = []
    for n in answer_new_links:
        section = section_ids[n['section_id']]
        edit = next((b['edit'] for b in reversed(section['blocks']) if b.get('edit')), section.get('edit'))
        changes.append(change_operations.make_change(ctx, 'media_links', 'links.new', None, {'href': n['href'], 'anchor': n['anchor']},
                                       target=change_operations.target_of(edit, placement=f'inside "{section["heading"]}"'), op='insert_node', confidence=0.6,
                                       html=f'<a href="{n["href"]}">{expected_page_preview_renderer.escaped_html_keeping_inline_tags(n["anchor"])}</a>',
                                       rationale=n.get('reason') or 'Contextual internal link to a related page'))
    return changes


def check_media_links(ctx, prior, writer):
    """Selects weak alts / generic anchors / unlinked site URLs, asks the model, and turns its answer into changes."""
    intent = intent_check_data(prior)
    images = images_needing_alt(ctx)
    links = links_with_generic_anchors(ctx)
    already = {l['href'] for l in ctx['links']}
    candidates = [u for u in ctx['site_urls'] if u['url'] != ctx['url'] and u['url'] not in already]
    if not images and not links and not candidates:
        return check_result(status='skipped', data={'reason': 'no weak alts, no generic anchors and no unlinked site URLs'})
    plan = plan_of(prior)
    section_ids = {f's{i + 1}': s for i, s in enumerate(ctx['sections']) if not s['data_driven']}
    packet = {'images': [{'id': iid, 'src': i['src'], 'alt': i.get('alt'), 'alt_status': st, 'data_driven': st == 'composed' or
                          (i.get('alt_edit') or {}).get('kind') == 'json'} for iid, i, st in images],
              'links': [{'id': l['id'], 'href': l['href'], 'anchor': l['anchor'], 'section': l.get('section')} for l in links],
              'site_urls': [{'url': u['url'], 'title': u['title']} for u in candidates][:20],
              'sections': [{'id': sid, 'heading': s['heading']} for sid, s in section_ids.items()],
              'intent': {k: intent.get(k) for k in ('primary_query', 'entities')}, 'brand': brand(ctx, prior),
              'h1': plan.get('h1'), 'stack': {'framework': ctx['framework'], 'head_scope': ctx['head_scope']}}
    image_ids = {iid: (i, st) for iid, i, st in images}
    link_ids = {l['id']: l for l in links}
    candidate_urls = {u['url'] for u in candidates}
    validate = media_links_answer_validator(ctx, image_ids, link_ids, candidate_urls, section_ids)
    answer, meta = writer.write('media-links', packet, validate, LINKS_SCHEMA)
    changes = (alt_text_changes(ctx, answer['alts'], image_ids)
               + anchor_text_changes(ctx, answer['anchors'], link_ids)
               + new_internal_link_changes(ctx, answer['new_links'], section_ids))
    return check_result(data=answer, changes=changes, meta=meta)


class ImageAltAndInternalLinksCheck(BaseSeoCheck):
    """Check: Alt text for weak/missing alts, better generic anchors, up to three internal links (model, small)."""

    name = 'media_links'
    skill = 'media-links'
    seo_category = 'on_page'
    uses_model = True
    depends_on = ('intent',)

    def run(self, ctx, prior, writer):
        return check_media_links(ctx, prior, writer)
