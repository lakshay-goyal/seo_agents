"""The before/after views of one page's consolidated proposals (used by PageChangeProposals.consolidated()):

    keywords_served_by(change, keywords, names)  target keywords / questions / prompts a change serves (`serves`)
    checklist(page, final)                        CHECKLIST_ITEMS: is each item fine today (before), and after the changes?
    keyword_coverage(page, changes, keywords)     per keyword role: where the primary sits, which questions / prompts
                                                  are answered, before and after

An "after" value is True (already fine, or a proposed change fixes it), 'blocked' / 'needs_input' (the change that
would fix it waits), or False (nothing fixes it). Which changes work on which checklist row and keyword placement is
in change_field_meanings.py (checklist_items, keyword_placement). `page` is the PageContext of the page.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from seo_agents.seo_optimization.change_proposals.change_field_meanings import (checklist_items_worked_on,
                                                                               keyword_placement_of)
from seo_agents.seo_optimization.content_validation import keyword_coverage_checks
from seo_agents.seo_optimization.content_validation import text_tokenization
from seo_agents.seo_optimization.content_validation.content_policy import PAGE_CONTENT_LIMITS

TEXT_SKIP_KEYS = frozenset({'src', 'href', '@id', '@type', '@context', 'url', 'sameAs'})
PRIMARY_PLACEMENTS = ('title', 'h1', 'meta_description', 'first_100_words')


# ---------------------------------------------------------------- serves
def headings_in(change):
    """The heading texts a change writes (a heading, a section heading, FAQ questions)."""
    value = change.get('value')
    if change['field'].startswith('headings.') and isinstance(value, str):
        return [value]
    if isinstance(value, dict) and isinstance(value.get('heading'), str):
        return [value['heading']]
    if change['field'] == 'content.faq' and isinstance(value, list):
        return [q.get('question') or '' for q in value if isinstance(q, dict)]
    return []


def keywords_served_by(change, keywords, names=()):
    """Target keywords, questions and conversational prompts a change serves (deterministic text match)."""
    text = ' '.join(text_tokenization.strings_in(change.get('value'), TEXT_SKIP_KEYS))
    if not text:
        return []
    out = [k for k in [keywords['primary']] + keywords['secondary'] + keywords['short_tail'] if k and keyword_coverage_checks.contains_query(text, k)]
    heads = headings_in(change)
    out += [q for q in keywords['questions'] if any(keyword_coverage_checks.covers_question(q, h, ignore=names) for h in heads)]
    have = text_tokenization.content_tokens(text)
    if len(text_tokenization.lowercase_words_without_markup(text)) >= PAGE_CONTENT_LIMITS['QUOTABLE_PASSAGE_WORDS'][0]:
        out += [p for p in keywords['conversational'] if text_tokenization.content_tokens(p) and len(text_tokenization.content_tokens(p) & have) / len(text_tokenization.content_tokens(p)) >= 0.5]
    return list(dict.fromkeys(out))


# ---------------------------------------------------------------- after values
def change_state(changes):
    """True when one of the changes is proposed, else 'blocked', else 'needs_input', else False (no change)."""
    for status, label in (('proposed', True), ('blocked', 'blocked'), ('needs_input', 'needs_input')):
        if any(c['status'] == status for c in changes):
            return label
    return False


def change_state_for_item(changes, item_name):
    """change_state() of the changes whose field works on checklist row `item_name`."""
    return change_state([c for c in changes if item_name in checklist_items_worked_on(c['field'])])


def h1_outcome(final, h1_count):
    """No H1 -> a headings.h1 change adds one; several -> every extra H1 needs its own headings.h1_extra change.
    headings.h1_extra is a tag change emitted as needs_input, so it yields 'needs_input', never True (fixed)."""
    if h1_count == 0:
        return change_state([c for c in final if c['field'] == 'headings.h1'])
    extras = [c for c in final if c['field'] == 'headings.h1_extra']
    if len({(c.get('target') or {}).get('key') or c['id'] for c in extras}) < h1_count - 1:
        return False
    return change_state(extras)


def rel_outcome(final, offending):
    """Fixed only when distinct links.rel change targets cover every offending (internal nofollow) link."""
    rel = [c for c in final if c['field'] == 'links.rel']
    if len({(c.get('target') or {}).get('key') or c['id'] for c in rel}) < offending:
        return False
    return change_state(rel)


# ---------------------------------------------------------------- checklist
@dataclass(frozen=True)
class ChecklistPageFacts:
    """What the checklist reads about the page before any change: computed once, shared by every item."""

    page: object
    h1s: list
    rendered_links: list
    keyword_placements: dict
    placements_current: dict
    canonical: object
    expected_canonical: str
    images_missing_alt: list

    @classmethod
    def from_page(cls, page):
        h1_records = [h for h in page.heading_outline() if h['level'] == 1]
        h1s = h1_records if page.get('heading_records') else [h for h in page['headings'] if h['level'] == 1]
        rendered_links = [l for l in page.get('links') or [] if isinstance(l, dict) and l.get('renders') is not False and l.get('href')]
        keyword_placements = page.keyword_placement_measurements()
        placements_current = keyword_placements.get('placements_current') or {}
        canonical = page.head_field_value('canonical')
        expected_canonical = page['absolute_url'] or page['url']
        return cls(page, h1s, rendered_links, keyword_placements, placements_current, canonical, expected_canonical,
                   page.images_with_missing_or_generic_alt())

    def internal_nofollow_link_count(self):
        return sum(1 for l in self.rendered_links if self.page.has_internal_nofollow(l))


@dataclass(frozen=True)
class ChecklistItem:
    """One before/after checklist row.

    name            the checklist key written to the report; a change works on it when its field's
                    change_field_meanings row lists the name in checklist_items
    is_met_before   (facts) -> bool: is the item already fine on the current page
    after_outcome   optional (facts, final, platform_config_changes) -> after value that replaces the
                    "a change works on it" outcome when the item was not met before
    """

    name: str
    is_met_before: Callable
    after_outcome: Callable | None = None


def _length_within(text, limits):
    return bool(text) and limits[0] <= len(text or '') <= limits[1]


# Report order of the checklist rows (the output dict keeps this order).
CHECKLIST_ITEMS = (
    ChecklistItem('title_tag', lambda f: _length_within(f.page['title'], PAGE_CONTENT_LIMITS['TITLE_CHARS'])),
    ChecklistItem('meta_description', lambda f: _length_within(f.page['description'], PAGE_CONTENT_LIMITS['DESCRIPTION_CHARS'])),
    ChecklistItem('single_h1', lambda f: len(f.h1s) == 1,
                  after_outcome=lambda f, final, platform_config_changes: h1_outcome(final, len(f.h1s))),
    ChecklistItem('direct_answer', lambda f: False),
    ChecklistItem('keyword_placement',
                  lambda f: all(f.placements_current.get(k) for k in ('title', 'h1', 'first_100_words', 'meta_description'))),
    ChecklistItem('image_alt_text', lambda f: not f.images_missing_alt),
    ChecklistItem('canonical', lambda f: bool(f.canonical) and f.canonical.rstrip('/') == f.expected_canonical.rstrip('/')),
    ChecklistItem('social_meta', lambda f: bool(f.page.social_tag_fields('og').get('title')) and bool(f.page.social_tag_fields('og').get('image'))),
    ChecklistItem('structured_data', lambda f: bool(f.page['json_ld'])),
    ChecklistItem('served_html', lambda f: f.page['head_scope'] != 'shared-shell',
                  after_outcome=lambda f, final, platform_config_changes: 'needs_platform_change' if platform_config_changes else False),
    ChecklistItem('questions_answered', lambda f: all(c.get('answered') for c in (f.keyword_placements.get('questions_current') or {}).values())),
    # skipped levels are advice-only (heading_structure): after = 'advice'
    ChecklistItem('heading_structure', lambda f: not f.page.skipped_heading_levels_in_own_outline(),
                  after_outcome=lambda f, final, platform_config_changes: 'advice'),
    ChecklistItem('internal_link_rel', lambda f: not any(f.page.has_internal_nofollow(l) for l in f.rendered_links),
                  after_outcome=lambda f, final, platform_config_changes: rel_outcome(final, f.internal_nofollow_link_count())),
)


def checklist(page, final):
    """{item name: {'before': ..., 'after': ...}} for every CHECKLIST_ITEMS row, in that order. `final` is every
    change of the page (changes + changes_more + site changes)."""
    facts = ChecklistPageFacts.from_page(page)
    met_before = [(item, item.is_met_before(facts)) for item in CHECKLIST_ITEMS]
    platform_config_changes = [c for c in final if c['op'] == 'platform_config']
    out = {}
    for item, before in met_before:
        if before:
            after = True
        elif item.after_outcome is not None:
            after = item.after_outcome(facts, final, platform_config_changes)
        else:
            after = change_state_for_item(final, item.name)
        out[item.name] = {'before': before, 'after': after}
    return out


# ---------------------------------------------------------------- keyword coverage
def keyword_coverage(page, changes, keywords):
    """Before/after per keyword role: where the primary sits, and whether each question/prompt is answered."""
    current = page.keyword_placement_measurements()
    placements = current.get('placements_current') or {}
    serving = lambda key: [c for c in changes if key in (c.get('serves') or [])]  # noqa: E731
    primary = {}
    for where in PRIMARY_PLACEMENTS:
        before = bool(placements.get(where))
        after = True if before else change_state([c for c in serving(keywords['primary']) if keyword_placement_of(c['field']) == where])
        primary[where] = {'before': before, 'after': after}
    secondary = {k: {'before': any(bool(x) for x in ((current.get('secondary_placements_current') or {}).get(k) or {}).values()),
                     'after_changes': [c['id'] for c in serving(k)]} for k in keywords['secondary']}
    questions = {}
    for q in keywords['questions']:
        before = bool(((current.get('questions_current') or {}).get(q) or {}).get('answered'))
        questions[q] = {'before': before, 'after': True if before else change_state(serving(q)), 'changes': [c['id'] for c in serving(q)]}
    prompts = {}
    for p in keywords['conversational']:
        row = (current.get('conversational_current') or {}).get(p) or {}
        before = bool(row.get('passage') and row.get('entity_explicit') and row.get('self_contained'))
        prompts[p] = {'before': before, 'after': True if before else change_state(serving(p)), 'changes': [c['id'] for c in serving(p)]}
    return {'source': keywords['source'], 'primary': keywords['primary'], 'primary_placements': primary, 'secondary': secondary,
            'questions': questions, 'conversational': prompts, 'stuffing_flags_current': current.get('stuffing_flags') or []}
