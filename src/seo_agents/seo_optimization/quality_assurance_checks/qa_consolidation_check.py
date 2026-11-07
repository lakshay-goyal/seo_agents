"""Check 21 (deterministic): scope gate, reference validation, dedup, the <=15-change view and the checklist.

Every change is annotated with `serves` (the target keywords / questions / prompts it serves) and the page gets a
before/after `keyword_coverage` table plus the fact-check quality verdict.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from seo_agents.seo_optimization.change_proposals import change_operations
from seo_agents.seo_optimization.content_validation import keyword_coverage_checks
from seo_agents.seo_optimization.content_validation import text_tokenization
from seo_agents.seo_optimization.change_proposals import expected_page_preview_renderer
from seo_agents.exploration_report_reader.page_field_accessors import field_value
from seo_agents.seo_optimization.content_validation.content_policy import PAGE_CONTENT_LIMITS
from seo_agents.seo_optimization.seo_check_framework.prior_check_result_readers import keywords_of, names_of
from seo_agents.seo_optimization.seo_check_framework.check_change_targets import platform_change
from seo_agents.seo_optimization.seo_check_framework.check_result_shape import check_result, strings_in
from seo_agents.seo_optimization.on_page_seo_checks.image_alt_and_internal_links_check import image_alt_quality_status
from seo_agents.seo_optimization.on_page_seo_checks.heading_structure_check import outline, skipped_levels, structural
from seo_agents.seo_optimization.technical_seo_checks.link_hygiene_check import internal_nofollow
from seo_agents.seo_optimization.seo_check_framework.base_seo_check import BaseSeoCheck


# ====================================================================== 21. QA: scope gate + consolidation + checklist (deterministic)
def change_state_for_fields(changes, *field_prefixes):
    """change_state() of the changes whose field starts with one of `field_prefixes`."""
    return change_state([c for c in changes if c['field'].startswith(field_prefixes)])


PLACEMENT_FIELDS = {'title': 'head.title', 'h1': 'headings.h1', 'meta_description': 'head.description',
                    'first_100_words': 'content.direct_answer'}


TEXT_SKIP_KEYS = frozenset({'src', 'href', '@id', '@type', '@context', 'url', 'sameAs'})


def headings_in(change):
    value = change.get('value')
    if change['field'].startswith('headings.') and isinstance(value, str):
        return [value]
    if isinstance(value, dict) and isinstance(value.get('heading'), str):
        return [value['heading']]
    if change['field'] == 'content.faq' and isinstance(value, list):
        return [q.get('question') or '' for q in value if isinstance(q, dict)]
    return []


def serves(change, kw, names=()):
    """Target keywords, questions and conversational prompts a change serves (deterministic text match)."""
    text = ' '.join(strings_in(change.get('value'), TEXT_SKIP_KEYS))
    if not text:
        return []
    out = [k for k in [kw['primary']] + kw['secondary'] + kw['short_tail'] if k and keyword_coverage_checks.contains_query(text, k)]
    heads = headings_in(change)
    out += [q for q in kw['questions'] if any(keyword_coverage_checks.covers_question(q, h, ignore=names) for h in heads)]
    have = text_tokenization.content_tokens(text)
    if len(text_tokenization.lowercase_words_without_markup(text)) >= PAGE_CONTENT_LIMITS['QUOTABLE_PASSAGE_WORDS'][0]:
        out += [p for p in kw['conversational'] if text_tokenization.content_tokens(p) and len(text_tokenization.content_tokens(p) & have) / len(text_tokenization.content_tokens(p)) >= 0.5]
    return list(dict.fromkeys(out))


def change_state(changes):
    for status, label in (('proposed', True), ('blocked', 'blocked'), ('needs_input', 'needs_input')):
        if any(c['status'] == status for c in changes):
            return label
    return False


def keyword_coverage(prior, final, kw):
    """Before/after per keyword role: where the primary sits, and whether each question/prompt is answered."""
    current = (prior.get('keyword_plan') or {}).get('data') or {}
    placements = current.get('placements_current') or {}
    serving = lambda key: [c for c in final if key in (c.get('serves') or [])]  # noqa: E731
    primary = {}
    for where, field in PLACEMENT_FIELDS.items():
        before = bool(placements.get(where))
        after = True if before else change_state([c for c in serving(kw['primary']) if c['field'] == field])
        primary[where] = {'before': before, 'after': after}
    secondary = {k: {'before': any(bool(x) for x in ((current.get('secondary_placements_current') or {}).get(k) or {}).values()),
                     'after_changes': [c['id'] for c in serving(k)]} for k in kw['secondary']}
    questions = {}
    for q in kw['questions']:
        before = bool(((current.get('questions_current') or {}).get(q) or {}).get('answered'))
        questions[q] = {'before': before, 'after': True if before else change_state(serving(q)), 'changes': [c['id'] for c in serving(q)]}
    prompts = {}
    for p in kw['conversational']:
        row = (current.get('conversational_current') or {}).get(p) or {}
        before = bool(row.get('passage') and row.get('entity_explicit') and row.get('self_contained'))
        prompts[p] = {'before': before, 'after': True if before else change_state(serving(p)), 'changes': [c['id'] for c in serving(p)]}
    return {'source': kw['source'], 'primary': kw['primary'], 'primary_placements': primary, 'secondary': secondary,
            'questions': questions, 'conversational': prompts, 'stuffing_flags_current': current.get('stuffing_flags') or []}


def h1_outcome(final, h1_count):
    """No H1 -> a headings.h1 change adds one; several -> every extra H1 needs its own headings.h1_extra change.
    headings.h1_extra is a tag change emitted as needs_input, so it yields 'needs_input', never True (fixed)."""
    if h1_count == 0:
        return change_state_for_fields([c for c in final if c['field'] == 'headings.h1'], 'headings.h1')
    extras = [c for c in final if c['field'] == 'headings.h1_extra']
    if len({(c.get('target') or {}).get('key') or c['id'] for c in extras}) < h1_count - 1:
        return False
    return change_state_for_fields(extras, 'headings.h1_extra')


def rel_outcome(final, offending):
    """Fixed only when distinct links.rel change targets cover every offending (internal nofollow) link."""
    rel = [c for c in final if c['field'] == 'links.rel']
    if len({(c.get('target') or {}).get('key') or c['id'] for c in rel}) < offending:
        return False
    return change_state_for_fields(rel, 'links.rel')


@dataclass(frozen=True)
class ChecklistPageFacts:
    """What the checklist reads about the page before any change: computed once, shared by every item."""

    ctx: dict
    h1s: list
    rendered_links: list
    keyword_plan: dict
    placements_current: dict
    canonical: object
    expected_canonical: str
    images_missing_alt: list

    @classmethod
    def from_page(cls, ctx, prior):
        h1_records = [h for h in outline(ctx) if h['level'] == 1]
        h1s = h1_records if ctx.get('heading_records') else [h for h in ctx['headings'] if h['level'] == 1]
        rendered_links = [l for l in ctx.get('links') or [] if isinstance(l, dict) and l.get('renders') is not False and l.get('href')]
        keyword_plan = (prior.get('keyword_plan') or {}).get('data') or {}
        placements_current = keyword_plan.get('placements_current') or {}
        canonical = field_value(ctx['head'].get('canonical'))
        expected_canonical = ctx['absolute_url'] or ctx['url']
        images_missing_alt = [i for i in ctx['images'] if i.get('src') and image_alt_quality_status(i) in ('missing', 'generic')]
        return cls(ctx, h1s, rendered_links, keyword_plan, placements_current, canonical, expected_canonical, images_missing_alt)


@dataclass(frozen=True)
class ChecklistItem:
    """One before/after checklist row.

    name            the checklist key written to the report
    is_met_before   (facts) -> bool: is the item already fine on the current page
    after_fields    change-field prefixes whose changes fix the item: after = change_state_for_fields(final, *after_fields)
    after_outcome   optional (facts, final, platform_config_changes) -> after value that replaces the field-prefix
                    outcome when the item was not met before (items whose fix needs more than "a change exists")
    """

    name: str
    is_met_before: Callable
    after_fields: tuple
    after_outcome: Callable | None = None


def _length_within(text, limits):
    return bool(text) and limits[0] <= len(text or '') <= limits[1]


def _internal_nofollow_link_count(facts):
    return sum(1 for l in facts.rendered_links if internal_nofollow(l, facts.ctx))


# Report order of the checklist rows (the output dict keeps this order).
CHECKLIST_ITEMS = (
    ChecklistItem('title_tag', lambda f: _length_within(f.ctx['title'], PAGE_CONTENT_LIMITS['TITLE_CHARS']), ('head.title',)),
    ChecklistItem('meta_description', lambda f: _length_within(f.ctx['description'], PAGE_CONTENT_LIMITS['DESCRIPTION_CHARS']),
                  ('head.description',)),
    ChecklistItem('single_h1', lambda f: len(f.h1s) == 1, ('headings.h1',),
                  after_outcome=lambda f, final, platform_config_changes: h1_outcome(final, len(f.h1s))),
    ChecklistItem('direct_answer', lambda f: False, ('content.direct_answer',)),
    ChecklistItem('keyword_placement',
                  lambda f: all(f.placements_current.get(k) for k in ('title', 'h1', 'first_100_words', 'meta_description')),
                  ('head.title', 'headings.h1', 'content.direct_answer')),
    ChecklistItem('image_alt_text', lambda f: not f.images_missing_alt, ('images.alt',)),
    ChecklistItem('canonical', lambda f: bool(f.canonical) and f.canonical.rstrip('/') == f.expected_canonical.rstrip('/'),
                  ('technical.canonical',)),
    ChecklistItem('social_meta', lambda f: bool((f.ctx['head'].get('og') or {}).get('title')) and bool((f.ctx['head'].get('og') or {}).get('image')),
                  ('head.social', 'head.og')),
    ChecklistItem('structured_data', lambda f: bool(f.ctx['json_ld']), ('head.json_ld',)),
    ChecklistItem('served_html', lambda f: f.ctx['head_scope'] != 'shared-shell', ('platform.prerender',),
                  after_outcome=lambda f, final, platform_config_changes: 'needs_platform_change' if platform_config_changes else False),
    ChecklistItem('questions_answered', lambda f: all(c.get('answered') for c in (f.keyword_plan.get('questions_current') or {}).values()),
                  ('content.section', 'content.faq', 'headings.h2', 'headings.h3')),
    # skipped levels are advice-only (heading_structure): after = 'advice'
    ChecklistItem('heading_structure', lambda f: not skipped_levels(structural(outline(f.ctx))), (),
                  after_outcome=lambda f, final, platform_config_changes: 'advice'),
    ChecklistItem('internal_link_rel', lambda f: not any(internal_nofollow(l, f.ctx) for l in f.rendered_links), ('links.rel',),
                  after_outcome=lambda f, final, platform_config_changes: rel_outcome(final, _internal_nofollow_link_count(f))),
)


def checklist(ctx, prior, final):
    """{item name: {'before': ..., 'after': ...}} for every CHECKLIST_ITEMS row, in that order.

    All before values are read first, then the platform_config changes, then each after value (the old evaluation order)."""
    facts = ChecklistPageFacts.from_page(ctx, prior)
    met_before = [(item, item.is_met_before(facts)) for item in CHECKLIST_ITEMS]
    platform_config_changes = [c for c in final if c['op'] == 'platform_config']
    out = {}
    for item, before in met_before:
        after = True if before else change_state_for_fields(final, *item.after_fields)
        if item.after_outcome is not None and not before:
            after = item.after_outcome(facts, final, platform_config_changes)
        out[item.name] = {'before': before, 'after': after}
    return out


def check_qa(ctx, prior, writer=None):
    collected, advice, inputs, site_changes = [], [], [], []
    from seo_agents.seo_optimization.seo_check_framework.seo_check_factory import CHECK_RUN_ORDER  # factory imports this module
    for name in CHECK_RUN_ORDER:
        res = prior.get(name) or {}
        collected += res.get('changes') or []
        advice += res.get('advice') or []
        inputs += res.get('client_inputs') or []
        site_changes += res.get('site_changes') or []
    kw = keywords_of(prior)
    for change in collected:
        change['serves'] = serves(change, kw, names_of(ctx, prior))
    gated, needs_prerender, needs_per_route = change_operations.gate(collected, ctx)
    if needs_per_route and not any(c['id'] == 'chg_per_route_head' for c in site_changes):
        site_changes.append(platform_change('platform.per_route_head', 'head shared by several routes',
                                            'Give each route its own title/description/canonical/JSON-LD',
                                            where=ctx['recipe'].get('mechanism') or 'per-route head', hosting=ctx['hosting'],
                                            rationale='The head lives in a shared layout; per-route values need the stack\'s head API',
                                            change_id='chg_per_route_head'))
    changes, more = change_operations.consolidate(gated, ctx)
    for change in changes + more:  # a claim the fact check could not support stays blocked whatever the gate decided
        if change.get('blocked_by') == 'fact_check':
            change['status'] = 'blocked'
    seen_inputs, unique_inputs = set(), []
    for item in inputs:
        key = (item['needed'], item.get('change'))
        if key not in seen_inputs:
            seen_inputs.add(key)
            unique_inputs.append(item)
    failed = {k: r.get('errors') for k, r in prior.items() if (r or {}).get('status') == 'failed'}
    final = changes + more + site_changes
    quality = ((prior.get('fact_check') or {}).get('data') or {}).get('quality')
    return check_result(data={'changes': changes, 'changes_more': more, 'advice': advice, 'client_inputs': unique_inputs,
                        'site_changes': site_changes, 'checklist': checklist(ctx, prior, final),
                        'keyword_coverage': keyword_coverage(prior, changes + more, kw), 'quality': quality,
                        'expected_page_html': expected_page_preview_renderer.page_from_changes(changes + more, ctx), 'failed_checks': failed,
                        'needs_prerender': needs_prerender})


class QaConsolidationCheck(BaseSeoCheck):
    """Check: Scope gate, reference validation, dedup/conflicts, the <=15-change view and the before/after checklist (deterministic)."""

    name = 'qa'
    skill = 'qa-consolidation'
    seo_category = 'quality_assurance'
    uses_model = False
    depends_on = ()

    def run(self, ctx, prior, writer):
        return check_qa(ctx, prior, writer)
