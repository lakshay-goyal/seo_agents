"""Check 3 (model, mid): one plan for title, meta description, H1, outline, answer-first opening, sections, FAQ and a
next-step link.

With researched keywords (query_source `keyword-research`) the validator also requires the primary keyword in the
title and H1, every question keyword covered by an H2/H3 (or FAQ) with a direct 40-60 word answer
(or declared `unanswerable` from the facts), and every researched keyword within the stuffing caps.
"""

from __future__ import annotations

from dataclasses import dataclass

from seo_agents.seo_optimization.change_proposals import change_operations
from seo_agents.seo_optimization.change_proposals import expected_page_preview_renderer
from seo_agents.seo_optimization.content_validation import answer_shape_checks
from seo_agents.seo_optimization.content_validation import content_block_checks
from seo_agents.seo_optimization.content_validation import keyword_coverage_checks
from seo_agents.seo_optimization.content_validation import keyword_density
from seo_agents.seo_optimization.content_validation import link_and_anchor_checks
from seo_agents.seo_optimization.content_validation import number_grounding
from seo_agents.seo_optimization.content_validation import text_tokenization
from seo_agents.exploration_report_reader.page_brief_and_facts import numbered_page_facts
from seo_agents.seo_optimization.content_validation.content_policy import PAGE_CONTENT_LIMITS
from seo_agents.seo_optimization.seo_check_framework.prior_check_result_readers import (RESEARCHED, brand,
                                                                                        intent_check_data, keywords_of,
                                                                                        site_type)
from seo_agents.seo_optimization.seo_check_framework.check_change_targets import add_target, first_main_edit
from seo_agents.seo_optimization.seo_check_framework.page_context_readers import numbers_allowed, site_url_set
from seo_agents.seo_optimization.seo_check_framework.page_type_classification import page_type
from seo_agents.seo_optimization.seo_check_framework.check_result_shape import check_result
from seo_agents.seo_optimization.on_page_seo_checks.heading_structure_check import primary_h1
from seo_agents.seo_optimization.seo_check_framework.base_seo_check import BaseSeoCheck

# ====================================================================== 3. page plan (mid, one call)
PAGE_PLAN_SCHEMA = {'type': 'object', 'required': ['title', 'description', 'h1', 'outline', 'direct_answer', 'sections', 'faq', 'fact_slots']}


def faq_allowed(ctx, prior):
    intent = intent_check_data(prior).get('intent')
    if intent == 'navigational' or site_type(ctx, prior) == 'personal':
        return PAGE_CONTENT_LIMITS['FAQ_ITEMS_NAVIGATIONAL'][1]
    return PAGE_CONTENT_LIMITS['FAQ_ITEMS'][1]


def keyword_packet(ctx, prior, intent, urls):
    """What the writer must target when keywords were researched (None for model hypotheses)."""
    if intent.get('query_source') != RESEARCHED:
        return None
    kw = keywords_of(prior)
    current = (prior.get('keyword_plan') or {}).get('data') or {}
    titles = {u['url']: u['title'] for u in ctx['site_urls']}
    cluster = intent.get('cluster') or {}
    linked = [u for u in [cluster.get('pillar_url')] + list(cluster.get('related_urls') or []) if u and u in urls and u != ctx['url']]
    return {'source': RESEARCHED, 'primary': kw['primary'], 'secondary': kw['secondary'], 'short_tail': kw['short_tail'],
            'questions': kw['questions'], 'conversational': kw['conversational'],
            'questions_answered_now': [q for q, c in (current.get('questions_current') or {}).items() if c.get('answered')],
            'content_gaps': kw['content_gaps'], 'alignment_gaps': (current.get('alignment_gaps') or [])[:12],
            'journey_stage': intent.get('journey_stage'),
            'cluster': {'role': cluster.get('role'), 'pillar_url': cluster.get('pillar_url'),
                        'links': [{'url': u, 'title': titles.get(u)} for u in dict.fromkeys(linked)]}}


def question_slots(a, ctx, by_hid):
    """(label, heading, answer, new) for every place a question keyword can be answered in the plan."""
    slots = []
    for i, s in enumerate(a['sections']):
        first = s['blocks'][0] if s['blocks'] else {}
        slots.append((f'sections[{i}]', s['heading'], first.get('text') if first.get('tag') == 'p' else None, True))
    for i, q in enumerate(a['faq']):
        slots.append((f'faq[{i}]', q['question'], q['answer'], True))
    for i, item in enumerate(a['outline']):
        rid = item.get('replaces_id')
        if rid in by_hid:
            old = text_tokenization.lowercase_ascii_words_without_markup(by_hid[rid][0]['text'])
            current = next((s for s in ctx['sections'] if text_tokenization.lowercase_ascii_words_without_markup(s.get('heading') or '') == old), None)
            para = next((b['text'] for b in (current or {}).get('blocks') or [] if b.get('text')), None)
            slots.append((f'outline[{i}]', item['text'], para, False))
    return slots


def check_questions(a, keywords, ctx, by_hid, names=()):
    """Every researched question is answered: already on the page, in a new H2/H3 section or FAQ item whose heading
    covers it and opens with a direct 40-60 word answer, or declared unanswerable from the facts."""
    low, high = PAGE_CONTENT_LIMITS['QUESTION_ANSWER_WORDS']
    unanswerable = a.get('unanswerable') if isinstance(a.get('unanswerable'), list) else []
    skipped = set()
    for i, item in enumerate(unanswerable):
        if not isinstance(item, dict) or item.get('question') not in keywords['questions']:
            raise ValueError(f'unanswerable[{i}].question must be one of the question keywords verbatim')
        answer_shape_checks.text_length(item.get('needed'), 5, 160, f'unanswerable[{i}].needed')
        skipped.add(item['question'])
    a['unanswerable'] = unanswerable
    answered_now = set(keywords['questions_answered_now'])
    slots = question_slots(a, ctx, by_hid)
    covered = {}
    for question in keywords['questions']:
        if question in answered_now or question in skipped:
            continue
        slot = next((s for s in slots if keyword_coverage_checks.covers_question(question, s[1], ignore=names)), None)
        if slot is None:
            raise ValueError(f'question keyword "{question}" is not covered: add an H2/H3 section (or FAQ item) that asks it and '
                             f'opens with a direct {low}-{high} word answer, or list it in `unanswerable` when the facts cannot answer it')
        label, _, answer, new = slot
        if not answer:
            raise ValueError(f'{label} covers "{question}" but no paragraph answers it; open with a {low}-{high} word <p>')
        if new:
            answer_shape_checks.check_word_count_in_range(answer, low, high, f'{label} answer to "{question}"')
        covered[question] = label
    return covered


# ---- page plan rules: check_page_plan.validate calls them in this order (the first raised message goes back to the model)
def validate_head(a, ctx, others, keywords, primary, variants):
    """Title, meta description and H1: length, uniqueness, primary keyword, stuffing caps and grounding."""
    answer_shape_checks.require_json_keys(a, 'title', 'description', 'h1', 'outline', 'direct_answer', 'sections', 'faq', 'fact_slots')
    a['title'] = answer_shape_checks.text_length(a['title'], *PAGE_CONTENT_LIMITS['TITLE_CHARS'], 'title')
    if a['title'].lower() in {t.lower() for t in others}:
        raise ValueError('title duplicates another page title')
    a['description'] = answer_shape_checks.text_length(a['description'], *PAGE_CONTENT_LIMITS['DESCRIPTION_CHARS'], 'description')
    if '"' in a['description']:
        raise ValueError('remove double quotes from the description')
    a['h1'] = answer_shape_checks.text_length(a['h1'], *PAGE_CONTENT_LIMITS['H1_CHARS'], 'h1')
    if keywords:
        keyword_coverage_checks.primary_in(a['title'], primary, 'title')
        keyword_coverage_checks.primary_in(a['h1'], primary, 'h1')
    for key in ('title', 'description', 'h1'):
        keyword_density.no_stuffing(a[key], primary, name=key, short=True)
        keyword_density.keyword_caps(a[key], variants, name=key, short=True)
        number_grounding.require_numbers_grounded(a[key], ctx['corpus'], key)
        keyword_density.keeps_client_terms(a[key], ctx['corpus'], key)


def validate_outline(a, ctx, by_hid, primary):
    """New H2/H3 outline: levels, length, editable replacements, no duplicates, H2 count and hierarchy. Returns the H2 items."""
    outline = a['outline'] if isinstance(a['outline'], list) else None
    if outline is None:
        raise ValueError('outline must be a list (empty keeps the current headings)')
    levels, texts = [], []
    for i, item in enumerate(outline):
        if not isinstance(item, dict) or item.get('level') not in (2, 3):
            raise ValueError(f'outline[{i}].level must be 2 or 3')
        item['text'] = answer_shape_checks.text_length(item.get('text'), *PAGE_CONTENT_LIMITS['HEADING_CHARS'], f'outline[{i}].text')
        number_grounding.require_numbers_grounded(item['text'], ctx['corpus'], f'outline[{i}]')
        keyword_density.keeps_client_terms(item['text'], ctx['corpus'], f'outline[{i}]')
        rid = item.get('replaces_id')
        if rid is not None:
            if rid not in by_hid:
                raise ValueError(f'outline[{i}].replaces_id "{rid}" is not a heading id')
            if not by_hid[rid][0]['editable']:
                raise ValueError(f'outline[{i}] rewrites heading {rid} "{by_hid[rid][0]["text"]}", which is generated from data/a '
                                 'template shared by other items; leave it (set replaces_id null for new headings only)')
        levels.append(item['level'])
        texts.append(text_tokenization.lowercase_ascii_words_without_markup(item['text']))
    if len(set(texts)) != len(texts):
        raise ValueError('outline has duplicate headings')
    h2 = [o for o in outline if o['level'] == 2]
    if outline and not PAGE_CONTENT_LIMITS['H2_COUNT'][0] <= len(h2) <= PAGE_CONTENT_LIMITS['H2_COUNT'][1]:
        raise ValueError(f'outline has {len(h2)} H2s; need {PAGE_CONTENT_LIMITS["H2_COUNT"][0]}-{PAGE_CONTENT_LIMITS["H2_COUNT"][1]}')
    if outline:
        answer_shape_checks.heading_hierarchy([1] + levels)
    if sum(1 for o in h2 if keyword_density.phrase_count(o['text'], primary)) > 1:
        raise ValueError('primary query appears in more than one H2; use variants')
    return h2


def validate_direct_answer(a, ctx, urls):
    answer_shape_checks.check_word_count_in_range(a['direct_answer'], *PAGE_CONTENT_LIMITS['DIRECT_ANSWER_WORDS'], 'direct_answer')
    number_grounding.require_numbers_grounded(a['direct_answer'], ctx['corpus'], 'direct_answer', numbers_allowed(ctx))
    link_and_anchor_checks.check_inline_links_and_markup(a['direct_answer'], urls, 'direct_answer')
    keyword_density.keeps_client_terms(a['direct_answer'], ctx['corpus'], 'direct_answer')


def validate_sections(a, ctx, by_sid, assets, urls):
    """Section rewrites and new sections. Returns their (label, text) units."""
    units = []
    if not isinstance(a['sections'], list):
        raise ValueError('sections must be a list (empty = no section rewrites)')
    for i, s in enumerate(a['sections']):
        if not isinstance(s, dict) or not isinstance(s.get('blocks'), list) or not s['blocks']:
            raise ValueError(f'sections[{i}] needs heading and non-empty blocks')
        rid = s.get('replaces_id')
        if rid is not None and rid not in by_sid:
            raise ValueError(f'sections[{i}].replaces_id "{rid}" is not a section id')
        if rid is not None and by_sid[rid]['data_driven']:
            raise ValueError(f'sections[{i}] rewrites section {rid}, which renders a data list (.map over JSON); '
                             'do not replace it with static prose - add an intro paragraph as a new section or leave it')
        s['heading'] = answer_shape_checks.text_length(s.get('heading'), *PAGE_CONTENT_LIMITS['HEADING_CHARS'], f'sections[{i}].heading')
        for j, b in enumerate(s['blocks']):
            content_block_checks.check_block(b, assets=assets, urls=urls, corpus=ctx['corpus'], name=f'sections[{i}].blocks[{j}]',
                          allowed_numbers=numbers_allowed(ctx))
        text = ' '.join(t for b in s['blocks'] for t in content_block_checks.block_texts(b))
        keyword_density.keeps_client_terms(text, ctx['corpus'], f'sections[{i}]')
        units.append((f'sections[{i}]', text))
    return units


def validate_faq(a, ctx, max_faq, current_h2, h2, urls):
    """FAQ items: count, question form, no repeat of a heading, self-contained grounded answers. Returns their units."""
    units = []
    faq = a['faq'] if isinstance(a['faq'], list) else None
    if faq is None or len(faq) > max_faq:
        raise ValueError(f'faq must be a list of at most {max_faq} items (empty is fine)')
    headings_now = current_h2 + [o['text'] for o in h2] + [s['heading'] for s in a['sections']]
    for i, q in enumerate(faq):
        if not isinstance(q, dict):
            raise ValueError(f'faq[{i}] must be an object')
        q['question'] = answer_shape_checks.text_length(q.get('question'), 10, 120, f'faq[{i}].question')
        if not q['question'].endswith('?'):
            raise ValueError(f'faq[{i}].question must end with "?"')
        clash = next((h for h in headings_now if text_tokenization.token_jaccard_similar(q['question'], h)), None)
        if clash:
            raise ValueError(f'faq[{i}] repeats the heading "{clash}"; FAQ is only for questions the page headings do not cover')
        answer_shape_checks.check_word_count_in_range(q.get('answer') or '', *PAGE_CONTENT_LIMITS['FAQ_ANSWER_WORDS'], f'faq[{i}].answer')
        if answer_shape_checks.SELF_REFERENCE.search(q['answer']):
            raise ValueError(f'faq[{i}].answer must be self-contained')
        number_grounding.require_numbers_grounded(q['answer'], ctx['corpus'], f'faq[{i}].answer', numbers_allowed(ctx))
        link_and_anchor_checks.check_inline_links_and_markup(q['answer'], urls, f'faq[{i}].answer')
        units.append((f'faq[{i}]', q['answer']))
    return units


def check_fact_slots(a, fact_ids):
    slots = a['fact_slots'] if isinstance(a['fact_slots'], dict) else None
    if slots is None:
        raise ValueError('fact_slots must be an object {fact_id: slot}')
    unknown = [k for k in slots if k not in fact_ids]
    if unknown:
        raise ValueError('fact_slots uses unknown fact ids: ' + ', '.join(unknown[:5]))


def check_repetition(units):
    """No 8-word run is stated in two different units."""
    seen = {}
    for label, text in units:
        for sh in text_tokenization.shingles(text):
            if sh in seen and seen[sh] != label:
                raise ValueError(f'{label} repeats "{sh}" from {seen[sh]}; state each fact once (use fact_slots)')
            seen.setdefault(sh, label)


@dataclass
class PagePlanInputs:
    """Everything check_page_plan derives from ctx / prior before the model call; the packet and the validator read it."""

    intent: dict
    primary_query: str | None
    brand_name: str | None
    other_titles: list
    headings: list               # [{id: h1.., level, text, editable}] the model may rewrite
    headings_by_id: dict         # heading id -> (packet heading, heading record)
    sections: list               # [{id: s1.., heading, data_driven, blocks}]
    sections_by_id: dict         # section id -> section record
    fact_rows: list
    fact_ids: set
    max_faq: int
    site_urls: set
    asset_srcs: set
    current_h2_texts: list
    protected_terms: list        # brand, entities, current headings (+ researched keywords): never counted as stuffing
    keywords: dict | None        # researched keyword packet (None for model hypotheses)
    keyword_variants: list       # researched secondary + short-tail keywords


def page_plan_inputs(ctx, prior):
    intent = intent_check_data(prior)
    primary = intent.get('primary_query')
    name = brand(ctx, prior)
    others = [t for t in ctx['other_titles'] if t]
    headings = [{'id': f'h{i + 1}', 'level': h['level'], 'text': h['text'], 'editable': not h['data_driven'] and bool(h['edit'])}
                for i, h in enumerate(ctx['heading_records']) if h['text']]
    by_hid = {h['id']: (h, ctx['heading_records'][int(h['id'][1:]) - 1]) for h in headings}
    sections = [{'id': f's{i + 1}', 'heading': s['heading'], 'data_driven': s['data_driven'],
                 'blocks': [{'tag': b['tag'], 'text': b['text']} for b in s['blocks']][:12]}
                for i, s in enumerate(ctx['sections'])]
    by_sid = {s['id']: ctx['sections'][int(s['id'][1:]) - 1] for s in sections}
    fact_rows = numbered_page_facts(ctx)
    fact_ids = {f['id'] for f in fact_rows}
    max_faq = faq_allowed(ctx, prior)
    urls = site_url_set(ctx)
    assets = {a['src'] for a in ctx['assets']}
    current_h2 = [h['text'] for h in ctx['headings'] if h['level'] == 2]
    protected = [name or ''] + list(intent.get('entities') or []) + [h['text'] for h in ctx['headings']]
    keywords = keyword_packet(ctx, prior, intent, urls)
    variants = (keywords['secondary'] + keywords['short_tail']) if keywords else []
    if keywords:
        protected += [keywords['primary']] + variants
    return PagePlanInputs(intent=intent, primary_query=primary, brand_name=name, other_titles=others, headings=headings,
                          headings_by_id=by_hid, sections=sections, sections_by_id=by_sid, fact_rows=fact_rows,
                          fact_ids=fact_ids, max_faq=max_faq, site_urls=urls, asset_srcs=assets,
                          current_h2_texts=current_h2, protected_terms=protected, keywords=keywords,
                          keyword_variants=variants)


def page_plan_packet(ctx, prior, inputs):
    """What the model sees: page, intent, brand, headings, sections, facts, assets, links, FAQ limit, stack
    (+ researched keywords and competitor patterns when present)."""
    intent = inputs.intent
    packet = {
        'page': {'url': ctx['url'], 'lang': ctx['lang'], 'is_home': ctx['is_home'], 'title': ctx['title'], 'description': ctx['description'],
                 'site_type': site_type(ctx, prior), 'page_type': page_type(ctx, prior)},
        'intent': {k: intent.get(k) for k in ('primary_query', 'secondary_queries', 'user_questions', 'entities', 'intent', 'journey_stage')},
        'brand': inputs.brand_name, 'other_titles': inputs.other_titles, 'headings': inputs.headings, 'sections': inputs.sections,
        'facts': inputs.fact_rows,
        'assets': [{'src': a['src'], 'alt': a['alt'], 'type': a.get('type', 'image')} for a in ctx['assets']][:30],
        'links': [{'url': u['url'], 'title': u['title']} for u in ctx['site_urls'] if u['url'] != ctx['url']],
        'max_faq': inputs.max_faq, 'stack': {'framework': ctx['framework'], 'head_scope': ctx['head_scope']},
    }
    if inputs.keywords:
        packet['keywords'] = inputs.keywords
    if ctx.get('competitor_insights'):
        packet['competitors'] = ctx['competitor_insights']  # structure/patterns of ranking pages (no competitor text)
    return packet


def validate_page_plan_answer(a, ctx, inputs):
    """The model answer -> the page plan: head, outline, direct answer, sections, FAQ, fact slots, repetition, entity /
    keyword caps over the whole body, the CTA, and (with researched keywords) question coverage + keyword placements."""
    name, primary, keywords, urls = inputs.brand_name, inputs.primary_query, inputs.keywords, inputs.site_urls
    validate_head(a, ctx, inputs.other_titles, keywords, primary, inputs.keyword_variants)
    h2 = validate_outline(a, ctx, inputs.headings_by_id, primary)
    validate_direct_answer(a, ctx, urls)
    units = [('direct_answer', a['direct_answer'])]
    units += validate_sections(a, ctx, inputs.sections_by_id, inputs.asset_srcs, urls)
    units += validate_faq(a, ctx, inputs.max_faq, inputs.current_h2_texts, h2, urls)
    check_fact_slots(a, inputs.fact_ids)
    check_repetition(units)
    keyword_density.entity_cap(units, name, 'page plan')
    body = ' '.join(t for _, t in units)
    keyword_density.no_stuffing(body, primary, name='body', protected=inputs.protected_terms)
    keyword_density.keyword_caps(body, inputs.keyword_variants, name='body', protected=inputs.protected_terms)
    a['cta'] = check_cta(a.get('cta'), urls, ctx)
    if keywords:
        a['questions_covered'] = check_questions(a, keywords, ctx, inputs.headings_by_id, [name] + list(inputs.intent.get('entities') or []))
        a['placements_proposed'] = {'title': True, 'h1': True,
                                    'meta_description': keyword_coverage_checks.contains_query(a['description'], primary),
                                    'first_100_words': keyword_coverage_checks.contains_query(a['direct_answer'], primary)}
    return a


def unanswerable_question_inputs(ctx, answer):
    """One client input per question the plan declared unanswerable from the facts."""
    return [change_operations.client_input(ctx, f'[VERIFY: {item["needed"]}] to answer "{item["question"]}"', field='content.questions')
            for item in answer.get('unanswerable') or []]


def check_page_plan(ctx, prior, writer):
    inputs = page_plan_inputs(ctx, prior)
    packet = page_plan_packet(ctx, prior, inputs)

    def validate(a):
        return validate_page_plan_answer(a, ctx, inputs)

    answer, meta = writer.write('page-plan', packet, validate, PAGE_PLAN_SCHEMA)
    client_inputs = []
    if inputs.keywords:
        answer['keyword_source'] = RESEARCHED
        client_inputs = unanswerable_question_inputs(ctx, answer)
    return check_result(data=answer, changes=plan_changes(ctx, prior, answer, inputs.headings_by_id, inputs.sections_by_id), meta=meta,
                  client_inputs=client_inputs)


def check_cta(cta, urls, ctx):
    """Optional next-step link (journey stage): an existing site URL with a descriptive anchor."""
    if cta in (None, {}, ''):
        return None
    if not isinstance(cta, dict) or cta.get('href') not in urls or cta.get('href') == ctx['url']:
        raise ValueError('cta must be {"text", "href"} with href one of links[].url (another page), or null')
    link_and_anchor_checks.check_anchor(cta.get('text') or '', 'cta.text')
    number_grounding.require_numbers_grounded(cta['text'], ctx['corpus'], 'cta.text', numbers_allowed(ctx))
    return {'text': cta['text'].strip(), 'href': cta['href']}


def title_and_description_changes(ctx, a):
    """head.title and head.description when the plan's text differs from the current one."""
    head = ctx['head']
    changes = []
    same = lambda a_, b_: ' '.join(str(a_ or '').split()) == ' '.join(str(b_ or '').split())  # noqa: E731
    if not same(ctx['title'], a['title']):
        title_target = change_operations.target_of(head.get('title')) or add_target(ctx, 'head.title')
        changes.append(change_operations.make_change(ctx, 'page_plan', 'head.title', ctx['title'], a['title'], target=title_target,
                                       op='set_text' if ctx['title'] else 'insert_node', confidence=0.85,
                                       html=f'<title>{expected_page_preview_renderer.escaped_html_keeping_inline_tags(a["title"])}</title>', rationale='Unique, intent-matching title'))
    if not same(ctx['description'], a['description']):
        desc_target = change_operations.target_of(head.get('description'), attr='content') or add_target(ctx, 'head.description')
        changes.append(change_operations.make_change(ctx, 'page_plan', 'head.description', ctx['description'], a['description'], target=desc_target,
                                       op='set_attr' if ctx['description'] else 'insert_node', confidence=0.85,
                                       html=f'<meta name="description" content="{expected_page_preview_renderer.escaped_html_keeping_inline_tags(a["description"])}">',
                                       rationale='Answers the query in one line and gives a reason to click'))
    return changes


def h1_change(ctx, a):
    """headings.h1: replace the kept H1 (or insert one before the main content). Returns (changes, the H1 target)."""
    changes = []
    current_h1 = primary_h1(ctx)  # the same H1 heading_structure keeps (extra H1s are demoted there)
    if current_h1 is not None and not (isinstance(current_h1.get('text'), str) and current_h1['text'].strip()):
        current_h1 = None
    if current_h1:
        h1_target, h1_op = change_operations.target_of(current_h1.get('edit'), confidence=current_h1.get('confidence')), 'set_text'
    else:
        anchor = first_main_edit(ctx, heading=True) or first_main_edit(ctx)
        h1_target, h1_op = change_operations.target_of(anchor, placement='before'), 'insert_node'
    if not current_h1 or text_tokenization.lowercase_ascii_words_without_markup(current_h1['text']) != text_tokenization.lowercase_ascii_words_without_markup(a['h1']):
        changes.append(change_operations.make_change(ctx, 'page_plan', 'headings.h1', current_h1['text'] if current_h1 else None, a['h1'],
                                       target=h1_target, op=h1_op, confidence=0.8, html=f'<h1>{expected_page_preview_renderer.escaped_html_keeping_inline_tags(a["h1"])}</h1>',
                                       rationale='One H1 per route, inside the route\'s own content (never in the shared shell/header)'))
    return changes, h1_target


def outline_heading_changes(ctx, a, by_hid):
    """headings.h<level> for each outline item that rewords an existing heading."""
    changes = []
    for item in a['outline']:
        rid = item.get('replaces_id')
        if not rid:
            continue
        heading, record = by_hid[rid]
        if text_tokenization.lowercase_ascii_words_without_markup(heading['text']) == text_tokenization.lowercase_ascii_words_without_markup(item['text']):
            continue
        changes.append(change_operations.make_change(ctx, 'page_plan', f'headings.h{item["level"]}', heading['text'], item['text'],
                                       target=change_operations.target_of(record['edit'], confidence=record['confidence']), op='set_text',
                                       confidence=0.75, html=f'<h{item["level"]}>{expected_page_preview_renderer.escaped_html_keeping_inline_tags(item["text"])}</h{item["level"]}>',
                                       rationale=item.get('purpose') or 'Heading that maps the section to the search intent'))
    return changes


def main_content_changes(ctx, a, by_sid, h1_target):
    """The direct answer after the H1, rewritten / new sections, the CTA and the visible FAQ."""
    changes = []
    anchor_after_h1 = (h1_target or {}).copy() if h1_target else None
    if anchor_after_h1:
        anchor_after_h1['placement'] = 'after the H1'
        anchor_after_h1['key'] = (anchor_after_h1.get('key') or '') + '|after-h1'
    changes.append(change_operations.make_change(ctx, 'page_plan', 'content.direct_answer', ctx['copy'][0] if ctx['copy'] else None, a['direct_answer'],
                                   target=anchor_after_h1, op='insert_node', confidence=0.75,
                                   html=f'<p>{expected_page_preview_renderer.escaped_html_keeping_inline_tags(a["direct_answer"])}</p>',
                                   rationale='Answer-first opening that fully answers the primary query'))
    last_block = next((b['edit'] for s in reversed(ctx['sections']) for b in reversed(s['blocks']) if b.get('edit')
                       and not s['data_driven']), None)
    for index, s in enumerate(a['sections']):
        rid = s.get('replaces_id')
        current = by_sid.get(rid) if rid else None
        if current:
            edits = [b['edit'] for b in current['blocks'] if b.get('edit')]
            target = change_operations.target_of(current.get('edit') or (edits[0] if edits else None))
            change = change_operations.make_change(ctx, 'page_plan', f'content.section[{index}]',
                                     {'heading': current['heading'], 'blocks': [{'tag': b['tag'], 'text': b['text']} for b in current['blocks']]},
                                     {'heading': s['heading'], 'blocks': s['blocks']}, target=target, op='set_text', confidence=0.7,
                                     html=expected_page_preview_renderer.render_section_html(s['heading'], s.get('level', 2), s['blocks']),
                                     rationale=s.get('purpose') or 'Structured, answer-first section',
                                     extra={'replaces_blocks': edits})
        else:
            target = change_operations.target_of(last_block, placement=f'after (new section {index + 1})') if last_block else None
            change = change_operations.make_change(ctx, 'page_plan', f'content.section[{index}]', None, {'heading': s['heading'], 'blocks': s['blocks']},
                                     target=target, op='insert_node', confidence=0.65,
                                     html=expected_page_preview_renderer.render_section_html(s['heading'], s.get('level', 2), s['blocks']),
                                     rationale=s.get('purpose') or 'Covers a question the page does not answer yet')
        changes.append(change)
    if a.get('cta'):
        target = change_operations.target_of(last_block, placement='end of main content (next step)') if last_block else None
        changes.append(change_operations.make_change(ctx, 'page_plan', 'content.cta', None, a['cta'], target=target, op='insert_node', confidence=0.6,
                                       html=f'<p><a href="{expected_page_preview_renderer.html.escape(a["cta"]["href"])}">{expected_page_preview_renderer.escaped_html_keeping_inline_tags(a["cta"]["text"])}</a></p>',
                                       rationale='Next step for the reader\'s journey stage (topic cluster link)'))
    if a['faq']:
        target = change_operations.target_of(last_block, placement='end of main content (FAQ)') if last_block else None
        changes.append(change_operations.make_change(ctx, 'page_plan', 'content.faq', None, a['faq'], target=target, op='insert_node', confidence=0.65,
                                       html=expected_page_preview_renderer.faq(a['faq']), rationale='Visible FAQ for follow-up questions the headings do not cover '
                                                                             '(mirrored verbatim in FAQPage JSON-LD)'))
    return changes


def plan_changes(ctx, prior, a, by_hid, by_sid):
    """Every page plan change, in page order: title, description, H1, outline headings, main content."""
    changes = title_and_description_changes(ctx, a)
    h1_changes, h1_target = h1_change(ctx, a)
    changes += h1_changes
    changes += outline_heading_changes(ctx, a, by_hid)
    changes += main_content_changes(ctx, a, by_sid, h1_target)
    return changes


class PagePlanCheck(BaseSeoCheck):
    """Check: One coherent plan: title, meta description, H1, headings, answer-first opening, sections, FAQ (model, mid)."""

    name = 'page_plan'
    skill = 'page-plan'
    seo_category = 'on_page'
    uses_model = True
    depends_on = ('intent',)

    def run(self, ctx, prior, writer):
        return check_page_plan(ctx, prior, writer)
