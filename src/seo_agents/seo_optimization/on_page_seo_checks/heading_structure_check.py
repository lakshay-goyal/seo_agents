"""Check 13 (deterministic): the current heading outline - one visible H1 in main content, no skipped levels, no empty
or duplicate headings."""

from __future__ import annotations

from seo_agents.seo_optimization.change_proposals import change_operations
from seo_agents.seo_optimization.change_proposals import expected_page_preview_renderer
from seo_agents.seo_optimization.content_validation import text_tokenization
from seo_agents.seo_optimization.content_validation.content_policy import PAGE_CONTENT_LIMITS
from seo_agents.seo_optimization.seo_check_framework.base_seo_check import BaseSeoCheck, check_result
from seo_agents.seo_optimization.seo_check_framework.page_context import PageContext, heading_text, skipped_levels

# ====================================================================== 13. heading structure (deterministic)
NO_H2_WORDS = 300


def demote_extra_h1s(ctx, h1s, keep, changes, note):
    """Several H1s: an h1 -> h2 tag change for each one except the kept main-content H1, plus one advice."""
    if len(h1s) > 1:
        unplaced = []
        for record in h1s:
            if record is keep:
                continue
            text = heading_text(record)
            target = change_operations.target_of(record.get('edit'), confidence=record.get('confidence'))
            if target is None or record.get('data_driven'):
                unplaced.append(text or '(empty)')
                continue
            # A tag change (h1 -> h2, text unchanged) has no exact op: emitted for the owner to apply (needs_input)
            changes.append(change_operations.make_change(ctx, 'heading_structure', 'headings.h1_extra', text or None, text or None,
                                           target=target, op='set_text', confidence=0.75, status='needs_input',
                                           html=f'<h2>{expected_page_preview_renderer.escaped_html_keeping_inline_tags(text)}</h2>',
                                           rationale='Change the element from h1 to h2 (tag change, text unchanged); one H1 per '
                                                     'page, keep the main-content H1',
                                           extra={'tag_from': 'h1', 'tag_to': 'h2', 'keep_h1': heading_text(keep) or None}))
        note('headings.multiple_h1', f'{len(h1s)} H1 elements on the page; keep one (the main-content title) and demote the rest '
             'to H2.', 'medium', {'h1s': [heading_text(h) or '(empty)' for h in h1s][:8], 'keep': heading_text(keep) or None,
                                  'no_edit_location': unplaced[:8]})


def note_h1_placement_and_visibility(h1s, note):
    """Advice when the H1 sits only in shared chrome, or is hidden."""
    if h1s:
        if not any(h.get('in_main') for h in h1s):
            note('headings.h1_outside_main', 'The only H1 is in the header/nav/footer (shared chrome); the H1 should be the '
                 'route\'s own title inside main content.', 'medium', {'h1s': [heading_text(h) for h in h1s][:5]})
        hidden = [h for h in h1s if h.get('visible') is False]
        if hidden:
            note('headings.h1_hidden', 'An H1 is hidden (display:none / off-screen); hidden headings carry little weight and '
                 'can look like cloaking. Make the page title visible.', 'high', {'h1s': [heading_text(h) for h in hidden][:5]})


def note_empty_headings(records, note):
    """Advice for heading elements without text; returns them."""
    empty = [h for h in records if not heading_text(h)]
    if empty:
        note('headings.empty', f'{len(empty)} heading element(s) have no text (icon-only or placeholder); give them text or '
             'use a non-heading element.', 'high' if any(h['level'] == 1 for h in empty) else 'medium',
             {'levels': ['H' + str(h['level']) for h in empty][:10]})
    return empty


def note_outline_order(own, data_only, note):
    """Skipped levels and headings before the first H1 in the route's own outline; returns the level jumps."""
    jumps = skipped_levels(own)
    if jumps:
        note('headings.skipped_levels', 'Heading levels skip (' + ', '.join(f'H{a}->H{b}' for a, b in jumps[:6]) + '); keep the '
             'outline nested one level at a time so the structure is machine-readable.', 'low' if data_only else 'medium',
             {'jumps': [f'H{a}->H{b}' for a, b in jumps][:10]})
    own_h1s = [h for h in own if h['level'] == 1]
    if own_h1s:
        first_h1 = own.index(own_h1s[0])
        before = [h for h in own[:first_h1] if h['level'] > 1]
        if before:
            note('headings.before_h1', f'{len(before)} heading(s) appear before the first H1 (often in the header/nav); the '
                 'page title should open the outline.', 'low', {'headings': [f"H{h['level']}: {heading_text(h)}" for h in before][:6]})
    return jumps


def note_duplicate_and_long_headings(own, records, note):
    """Advice for repeated headings (own outline) and headings over the character limit (all headings)."""
    seen = {}
    for h in own:
        key = text_tokenization.lowercase_ascii_words_without_markup(heading_text(h))
        if key:
            seen.setdefault(key, []).append(heading_text(h))
    repeated = {items[0]: len(items) for items in seen.values() if len(items) > 1}
    if repeated:
        note('headings.duplicate', 'Headings repeat on the page; each heading should describe its own section.', 'low',
             {'repeated': dict(list(repeated.items())[:8])})
    max_chars = PAGE_CONTENT_LIMITS['HEADING_CHARS'][1]
    long_ones = [heading_text(h) for h in records if len(heading_text(h)) > max_chars]
    if long_ones:
        note('headings.too_long', f'{len(long_ones)} heading(s) exceed {max_chars} characters; headings are labels, move detail '
             'into the paragraph below.', 'low', {'headings': [t[:120] for t in long_ones][:5]})


def note_long_page_without_h2(ctx, records, note):
    """Advice when a long main content has no H2 sections."""
    main_words = ctx.get('main_words') if isinstance(ctx.get('main_words'), int) else 0
    if main_words > NO_H2_WORDS and not any(h['level'] == 2 for h in records):
        note('headings.no_h2', f'{main_words} words of main content with no H2; break it into sections with descriptive H2s.',
             'medium', {'main_words': main_words})


def check_heading_structure(ctx, prior=None, writer=None):
    """Runs the heading steps in order: extra H1s, H1 placement, empty, outline order, duplicates/length, missing H2."""
    ctx = PageContext.of(ctx, prior or {})
    changes, advice = [], []
    records = ctx.heading_outline()
    note = lambda topic, text, impact='medium', evidence=None: advice.append(  # noqa: E731
        change_operations.advice(ctx, 'heading_structure', topic, text, impact=impact, evidence=evidence))
    data_only = bool(records) and all(h.get('data_driven') for h in records)
    h1s = [h for h in records if h['level'] == 1]
    keep = ctx.primary_h1()
    demote_extra_h1s(ctx, h1s, keep, changes, note)
    note_h1_placement_and_visibility(h1s, note)
    empty = note_empty_headings(records, note)
    # skipped levels / order / duplicates: only the route's own outline (main content, not data-driven)
    own = ctx.own_heading_outline()
    jumps = note_outline_order(own, data_only, note)
    note_duplicate_and_long_headings(own, records, note)
    note_long_page_without_h2(ctx, records, note)
    data = {'h1_count': len(h1s), 'headings': len(records), 'skipped_levels': [f'H{a}->H{b}' for a, b in jumps],
            'empty': len(empty), 'data_driven_only': data_only}
    return check_result(data=data, changes=changes, advice=advice)


class HeadingStructureCheck(BaseSeoCheck):
    """Check: One visible H1 in main content, no skipped levels, empty/duplicate/long headings, H2s on long pages (deterministic)."""

    name = 'heading_structure'
    skill = 'heading-structure'
    seo_category = 'on_page'
    uses_model = False
    depends_on = ()

    def run(self, ctx, prior, writer):
        return check_heading_structure(ctx, prior or {}, writer)
