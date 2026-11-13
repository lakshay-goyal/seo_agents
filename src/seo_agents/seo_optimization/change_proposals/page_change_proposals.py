"""PageChangeProposals: one page's change proposals, from the checks that propose them to the consolidated set the
reports show. A proposal's `status` is written only in this module: first_status() when the change is made,
move_status() for every later change (like OutreachLedger.transition in off_page_seo).

A change proposal is a dict, written as is to pages/<id>.json `changes` (output contract):
  {id, dedup_key, check, field, op, target:{key, file, pointer, line, col, end_col, attr, kind, scope, shared_by,
   template_n, confidence, verified, placement}, current, value, html?, framework_hint, impact, effort, confidence,
   depends_on, conflicts_with, supersedes, evidence:{facts, ...}, rationale, status, ...}
op     in set_text | set_attr | set_json | insert_node | remove | platform_config
status in proposed | blocked | needs_input
What a field means (head or not, page specific, default impact, ...) is in change_field_meanings.py.

The life of a proposal:
    make_change(...) / platform_change(...)   a check proposes a change; first_status() gives its first status
    PageChangeProposals.collect(page, check_names)
        every earlier check's changes (copied: no check result is ever edited), advice, client inputs and site
        changes, in run order, plus the fact check's verdicts
    .consolidated() -> ConsolidatedPageProposals, in this order:
        1. the fact-check verdicts are applied (FactCheckFreshnessCheck only returns verdicts, FACT_CHECK_VERDICTS)
        2. `serves`: the target keywords / questions / prompts each change serves (before_after_checklist.py)
        3. scope gate: a head field on a shared head waits for a platform change (blocked, depends_on chg_prerender
           or chg_per_route_head); page-specific content on a shared file needs the owner (needs_input); a
           per-route head platform change is added when needed
        4. reference validation, dedup by dedup_key, conflicts, the default view (<= DEFAULT_VIEW_CHANGES) and
           changes_more
        5. a change the fact check blocked stays blocked whatever steps 3-4 decided
        6. client inputs deduplicated; the before/after checklist and the keyword coverage (before_after_checklist.py)
    planned_values_shared_by_pages(pages) + mark_changes_duplicating_other_pages(pages, duplicates)
        the site pass after every page ran: a planned title / description / H1 that another page also plans becomes
        needs_input and names those pages in conflicts_with
"""

from __future__ import annotations

import copy
from dataclasses import dataclass
import hashlib
import re

from seo_agents.exploration_report_reader import head_tag_recipes
from seo_agents.seo_optimization.change_proposals import before_after_checklist
from seo_agents.seo_optimization.change_proposals.change_field_meanings import (IMPACT_RANK, default_impact,
                                                                               head_recipe_key, is_head_field,
                                                                               is_page_specific,
                                                                               is_per_rendered_instance)
from seo_agents.seo_optimization.content_validation.content_policy import PAGE_CONTENT_LIMITS
from seo_agents.seo_optimization.content_validation.text_tokenization import lowercase_ascii_words_without_markup

PLACEHOLDER_LINE = 1
EFFORT = {'set_text': 'S', 'set_attr': 'S', 'set_json': 'S', 'insert_node': 'M', 'remove': 'S', 'platform_config': 'M'}

# ---------------------------------------------------------------- statuses and why they change
PROPOSED, BLOCKED, NEEDS_INPUT = 'proposed', 'blocked', 'needs_input'
CHANGE_STATUSES = (PROPOSED, BLOCKED, NEEDS_INPUT)

UNSUPPORTED_CLAIM = 'a claim is not supported by the page facts'                # fact-check verdict
PLACEHOLDER_TO_FILL = 'the value holds a [VERIFY: ...] placeholder'              # fact-check verdict
HEAD_SHARED_BY_ROUTES = 'the head is shared by several routes'                   # scope gate
PAGE_SPECIFIC_ON_SHARED_FILE = 'page-specific content targets a shared file'     # scope gate
REFERENCE_PROBLEM = 'the edit location fails reference validation'               # consolidation
FACT_CHECK_BLOCK_KEPT = 'the fact check blocked it'                              # after consolidation
DUPLICATES_ANOTHER_PAGE = 'another page plans the same value'                    # site pass

STATUS_AFTER_MOVE = {
    UNSUPPORTED_CLAIM: BLOCKED,
    PLACEHOLDER_TO_FILL: NEEDS_INPUT,
    HEAD_SHARED_BY_ROUTES: BLOCKED,
    PAGE_SPECIFIC_ON_SHARED_FILE: NEEDS_INPUT,
    REFERENCE_PROBLEM: NEEDS_INPUT,
    FACT_CHECK_BLOCK_KEPT: BLOCKED,
    DUPLICATES_ANOTHER_PAGE: NEEDS_INPUT,
}


def first_status(requested, target, op):
    """The status a new change starts with: what the check asked for, except that a change without an edit location,
    or with one exploration did not verify, needs the owner (platform changes have no file target)."""
    if op == 'platform_config':
        return requested
    if target is None:
        return NEEDS_INPUT
    if target and not target.get('verified') and requested == PROPOSED:
        return NEEDS_INPUT
    return requested


def move_status(change, reason):
    """The one place a proposal's status changes after it was made: to STATUS_AFTER_MOVE[reason]."""
    change['status'] = STATUS_AFTER_MOVE[reason]


# ---------------------------------------------------------------- making a change
def change_id(page_id, dedup_key, op, scope):
    """'chg_' + a hash. Shared targets (template / layout / shell / platform) get a page-independent id so the site
    pass can merge them across pages."""
    seed = (dedup_key + '|' + op) if scope in ('template', 'layout', 'shell', 'platform') else (page_id + '|' + dedup_key + '|' + op)
    return 'chg_' + hashlib.sha1(seed.encode()).hexdigest()[:10]


def make_change(ctx, check, field, current, value, *, op, target=None, rationale='', html=None, impact=None,
                confidence=0.8, depends_on=(), status=PROPOSED, facts=(), extra=None, change_id_=None):
    """One atomic change proposal (the dict in the module docstring). `ctx` is the page context (None for a
    site-level change); `status` is the status the check asks for, first_status() decides."""
    page_id = ctx['page_id'] if ctx else 'site'
    key = (target or {}).get('key')
    dedup_key = (key + ('|' + field if op == 'insert_node' else '')) if key else 'field:' + field
    if op == 'insert_node' and key and (target or {}).get('placement'):
        dedup_key += '|' + target['placement']
    scope = (target or {}).get('scope') or 'unknown'
    change = {
        'id': change_id_ or change_id(page_id, dedup_key, op, scope), 'dedup_key': dedup_key, 'check': check, 'field': field,
        'op': op, 'target': target, 'current': current, 'value': value,
        'framework_hint': (ctx or {}).get('framework_hint'), 'impact': impact or default_impact(field),
        'effort': EFFORT.get(op, 'M'), 'confidence': round(float(confidence), 2), 'depends_on': list(depends_on),
        'conflicts_with': [], 'supersedes': [], 'evidence': {'facts': list(facts)}, 'rationale': rationale,
        'status': first_status(status, target, op),
    }
    if target is None and op != 'platform_config':
        change['evidence']['target'] = 'no edit location in the exploration JSON; the owner must choose where to apply it'
    if html:
        change['html'] = html
    if extra:
        change.update(extra)
    return change


def platform_target(where, hosting=None):
    """Target of a platform_config change: a hosting / server setting, not a file line."""
    return {'kind': 'platform', 'scope': 'platform', 'where': where, 'hosting': hosting, 'verified': True,
            'key': 'platform:' + re.sub(r'\W+', '_', (hosting or where or 'site'))[:40]}


def platform_change(field, current, value, *, where, hosting, rationale, change_id, impact='high'):
    """A site-scoped platform_config change (hosting / server / build setting) with a fixed id."""
    change = make_change(None, 'technical', field, current, value, target=platform_target(where, hosting), op='platform_config',
                         confidence=0.9, rationale=rationale, impact=impact, change_id_=change_id)
    change['scope'] = 'site'
    return change


# ---------------------------------------------------------------- fact-check verdicts
# The fact check result carries its verdicts under this key (not written to the reports): one per model-written change,
# {'check', 'change_index' (position in that check's changes), 'change_id', 'fact_check' (evidence), 'outcome'}.
FACT_CHECK_VERDICTS = 'change_verdicts'
CLAIM_SUPPORTED, CLAIM_UNSUPPORTED, CLAIM_HAS_PLACEHOLDER = 'supported', 'unsupported', 'placeholder'


def fact_check_verdict(check_name, change_index, change, evidence, outcome):
    """One verdict of the fact check on one model-written change (outcome: CLAIM_* above)."""
    return {'check': check_name, 'change_index': change_index, 'change_id': change['id'], 'fact_check': evidence,
            'outcome': outcome}


# ---------------------------------------------------------------- scope gate (audit §10)
def recipe_target(ctx, field):
    """Where the stack's head recipe puts this field for the route (a per-route head target, not verified)."""
    recipe = ctx.get('recipe') or {}
    key = head_recipe_key(field)
    specific = recipe.get(key) if key and recipe.get(key) else None
    target = {'kind': 'add', 'scope': 'page', 'where': specific or recipe.get('where') or 'route template',
              'mechanism': recipe.get('mechanism'), 'route': ctx['url'], 'verified': False,
              'key': f"route:{ctx['url']}:{field.split('[')[0]}"}
    if ctx.get('template') and not head_tag_recipes.matches_shell_file_pattern(ctx['template']):
        target['file'] = ctx['template']
    return target


def gate(changes, ctx):
    """Head changes on a shared shell/layout are blocked behind prerendering or a per-route head mechanism, and page
    specific content never targets a shared file. Returns (changes, needs_prerender, needs_per_route_head)."""
    head_scope = ctx.get('head_scope') or 'per-route'
    shared_shell = head_scope == 'shared-shell'
    needs_prerender = needs_per_route = False
    for change in changes:
        field, target = change['field'], change.get('target') or {}
        scope = target.get('scope')
        shared_by = target.get('shared_by') or []
        # Without shared_by from exploration, a shell/layout file counts as shared unless the stack gives every route
        # its own file (head_scope per-route, e.g. static HTML where index.html is just the home page).
        on_shared = scope in ('shell', 'layout') and (len(shared_by) > 1 or (not shared_by and head_scope != 'per-route'))
        if change['op'] == 'platform_config':
            continue
        if is_head_field(field) and (shared_shell or on_shared):
            dependency = 'chg_prerender' if shared_shell else 'chg_per_route_head'
            needs_prerender |= shared_shell
            needs_per_route |= not shared_shell
            move_status(change, HEAD_SHARED_BY_ROUTES)
            if dependency not in change['depends_on']:
                change['depends_on'].append(dependency)
            if target:
                change['shell_location'] = target
            change['target'] = recipe_target(ctx, field)
            change['dedup_key'] = change['target']['key']
            change['id'] = change_id(ctx['page_id'], change['dedup_key'], change['op'], 'page')
            change['framework_hint'] = (f"{ctx.get('framework') or 'this stack'}: every route is served the same <head>; "
                                        if shared_shell else f"{ctx.get('framework') or 'this stack'}: this head is shared by several routes; ") + \
                (ctx.get('recipe') or {}).get('mechanism', '')
        elif is_page_specific(field) and on_shared:
            move_status(change, PAGE_SPECIFIC_ON_SHARED_FILE)
            change['evidence']['scope'] = (f'target {target.get("file")} is a shared {scope} ({len(shared_by) or "several"} routes); '
                                           'apply in the route\'s own component instead')
    return changes, needs_prerender, needs_per_route


def per_route_head_change(ctx):
    """The platform change every head change on a shared layout waits for (chg_per_route_head)."""
    return platform_change('platform.per_route_head', 'head shared by several routes',
                           'Give each route its own title/description/canonical/JSON-LD',
                           where=ctx['recipe'].get('mechanism') or 'per-route head', hosting=ctx['hosting'],
                           rationale='The head lives in a shared layout; per-route values need the stack\'s head API',
                           change_id='chg_per_route_head')


# ---------------------------------------------------------------- consolidation
def reference_problems(change):
    """Reference validator: body inserts never into <head>; no per-instance op on a shared template line."""
    target = change.get('target') or {}
    problems = []
    anchor = str(target.get('anchor') or target.get('placement') or '')
    if change['op'] == 'insert_node' and not is_head_field(change['field']) and re.search(r'(?i)<head|</head', anchor):
        problems.append('body content cannot be inserted into <head>')
    if change['op'] in ('set_text', 'set_attr') and target.get('scope') == 'template' \
            and is_per_rendered_instance(change['field']):
        problems.append('per-instance edit on a shared template line (every rendered item would change); edit the data '
                        'item or change the template once for all items')
    if target.get('kind') in ('add', 'computed') and target.get('line') == PLACEHOLDER_LINE and not target.get('anchor'):
        problems.append('line 1 is a placeholder, not an edit location')
    return problems


CONFLICT_ID_SUFFIXES = 'bcdefghijklmnopqrstuvwxyz'


def conflicting_change_id(change_id_, used_ids):
    """The id of a change kept next to the one it conflicts with: '<id>_b', or '_c', '_d' ... when a third or later
    proposal conflicts on the same target, so every kept change has its own id."""
    for suffix in CONFLICT_ID_SUFFIXES:
        if change_id_ + '_' + suffix not in used_ids:
            return change_id_ + '_' + suffix
    return change_id_ + '_' + str(len(used_ids))


def consolidate(changes, ctx):
    """Reference validation, dedup by dedup_key (first/highest impact wins, others recorded in supersedes), conflicts
    (both changes are kept and name each other in conflicts_with), then split into the default view
    (<= DEFAULT_VIEW_CHANGES) and changes_more."""
    for change in changes:
        problems = reference_problems(change)
        if problems:
            move_status(change, REFERENCE_PROBLEM)
            change['evidence']['reference'] = problems
    ordered = sorted(changes, key=lambda c: (IMPACT_RANK.get(c['impact'], 3), -c['confidence']))
    kept, by_key, by_id = [], {}, {}
    for change in ordered:
        same = by_key.get(change['dedup_key']) or by_id.get(change['id'])
        if same is not None:
            if same['value'] == change['value'] or same['op'] == change['op']:
                if change['id'] != same['id']:
                    same['supersedes'].append(change['id'])
                continue
            # Rename first: conflicts_with must hold the id the change is written with, not the one it had.
            change['id'] = conflicting_change_id(change['id'], by_id)
            same['conflicts_with'].append(change['id'])
            change['conflicts_with'].append(same['id'])
        by_key.setdefault(change['dedup_key'], change)
        by_id[change['id']] = change
        kept.append(change)
    limit = PAGE_CONTENT_LIMITS['DEFAULT_VIEW_CHANGES'][1]
    rank = {PROPOSED: 0, BLOCKED: 1, NEEDS_INPUT: 2}
    view = sorted(kept, key=lambda c: (IMPACT_RANK.get(c['impact'], 3), rank.get(c['status'], 3), -c['confidence']))
    main = [c for c in view if c['confidence'] >= 0.5][:limit]
    chosen = {c['id'] for c in main}
    return main, [c for c in view if c['id'] not in chosen]


# ---------------------------------------------------------------- one page's proposal set
@dataclass(frozen=True)
class ConsolidatedPageProposals:
    """What the QA check reports for one page (the keys of its result data)."""

    changes: list            # the default view: at most DEFAULT_VIEW_CHANGES deduplicated changes
    changes_more: list       # every other kept change
    advice: list
    client_inputs: list      # deduplicated by (needed, change)
    site_changes: list       # platform changes raised on this page (merged across pages by the site pass)
    needs_prerender: bool
    checklist: dict          # {item: {'before', 'after'}}
    keyword_coverage: dict


class PageChangeProposals:
    """Every change proposal of one page, and the steps that turn them into ConsolidatedPageProposals.

    page          the PageContext of the page (facts + earlier check results)
    changes       copies of every check's changes, in run order
    located_at    (check name, index in that check's changes) of each entry of `changes`
    verdicts      the fact check's verdicts (FACT_CHECK_VERDICTS of its result)
    """

    def __init__(self, page, changes, located_at, advice, client_inputs, site_changes, verdicts):
        self.page = page
        self.changes = changes
        self.located_at = located_at
        self.advice = advice
        self.client_inputs = client_inputs
        self.site_changes = site_changes
        self.verdicts = verdicts

    @classmethod
    def collect(cls, page, check_names_in_run_order):
        """The proposals of every check in `check_names_in_run_order` that ran on the page (changes are copied, so the
        steps below never edit a check's own result)."""
        changes, located_at, advice, client_inputs, site_changes = [], [], [], [], []
        for name in check_names_in_run_order:
            result = page.earlier_result(name)
            for index, change in enumerate(result.get('changes') or []):
                changes.append(copy.deepcopy(change))
                located_at.append((name, index))
            advice += result.get('advice') or []
            client_inputs += result.get('client_inputs') or []
            site_changes += result.get('site_changes') or []
        verdicts = page.earlier_result('fact_check').get(FACT_CHECK_VERDICTS) or []
        return cls(page, changes, located_at, advice, client_inputs, site_changes, verdicts)

    def apply_fact_check_verdicts(self):
        """Each verdict's evidence goes to evidence.fact_check; an unsupported claim blocks the change
        (blocked_by: fact_check), a [VERIFY: ...] placeholder makes it needs_input."""
        position = {located: change for located, change in zip(self.located_at, self.changes)}
        for verdict in self.verdicts:
            change = position.get((verdict['check'], verdict['change_index']))
            if change is None:
                continue
            change['evidence']['fact_check'] = verdict['fact_check']
            if verdict['outcome'] == CLAIM_UNSUPPORTED:
                move_status(change, UNSUPPORTED_CLAIM)
                change['blocked_by'] = 'fact_check'
            elif verdict['outcome'] == CLAIM_HAS_PLACEHOLDER:
                move_status(change, PLACEHOLDER_TO_FILL)

    def unique_client_inputs(self):
        """Client inputs without repeats of the same (needed, change)."""
        seen, unique = set(), []
        for item in self.client_inputs:
            key = (item['needed'], item.get('change'))
            if key not in seen:
                seen.add(key)
                unique.append(item)
        return unique

    def consolidated(self):
        """Steps 1-6 of the module docstring -> ConsolidatedPageProposals."""
        page = self.page
        self.apply_fact_check_verdicts()
        keywords, names = page.target_keywords(), page.brand_and_entity_names()
        for change in self.changes:
            change['serves'] = before_after_checklist.keywords_served_by(change, keywords, names)
        gated, needs_prerender, needs_per_route = gate(self.changes, page)
        site_changes = list(self.site_changes)
        if needs_per_route and not any(c['id'] == 'chg_per_route_head' for c in site_changes):
            site_changes.append(per_route_head_change(page))
        changes, more = consolidate(gated, page)
        for change in changes + more:
            if change.get('blocked_by') == 'fact_check':
                move_status(change, FACT_CHECK_BLOCK_KEPT)
        final = changes + more + site_changes
        return ConsolidatedPageProposals(
            changes=changes, changes_more=more, advice=self.advice, client_inputs=self.unique_client_inputs(),
            site_changes=site_changes, needs_prerender=needs_prerender,
            checklist=before_after_checklist.checklist(page, final),
            keyword_coverage=before_after_checklist.keyword_coverage(page, changes + more, keywords))


# ---------------------------------------------------------------- site pass: values several pages plan
DUPLICATE_KINDS = (('title', 'head.title'), ('description', 'head.description'), ('h1', 'headings.h1'))


def planned_values_shared_by_pages(pages, key):
    """[{value, pages}] for a planned `key` value (title, description, h1) that more than one page plans.
    `pages` maps page id -> PageContext."""
    seen = {}
    for page_id, page in pages.items():
        text = page.page_plan().get(key)
        if text:
            seen.setdefault(lowercase_ascii_words_without_markup(text), []).append(page_id)
    return [{'value': k, 'pages': ids} for k, ids in seen.items() if len(ids) > 1]


def planned_duplicates(pages):
    """{'title' | 'description' | 'h1': planned_values_shared_by_pages(...)} (site.json `duplicates`)."""
    return {kind: planned_values_shared_by_pages(pages, kind) for kind, _field in DUPLICATE_KINDS}


def mark_changes_duplicating_other_pages(pages, duplicates):
    """The QA results of the pages whose planned title / description / H1 change duplicates another page's: that
    change becomes needs_input and lists the other pages in conflicts_with. Returns {page id: {'qa': new result}}
    (the earlier QA result is not edited)."""
    field_of = dict(DUPLICATE_KINDS)
    copied, marked = {}, set()
    for kind, groups in duplicates.items():
        for group in groups:
            for page_id in group['pages']:
                if page_id not in copied:
                    copied[page_id] = qa_result_with_copied_changes(pages[page_id].earlier_result('qa'))
                data = copied[page_id].get('data') or {}
                for change in (data.get('changes') or []) + (data.get('changes_more') or []):
                    if change['field'] == field_of[kind] and lowercase_ascii_words_without_markup(str(change['value'])) == group['value']:
                        move_status(change, DUPLICATES_ANOTHER_PAGE)
                        change['conflicts_with'] = sorted(set(change['conflicts_with']) | {f'page:{p}' for p in group['pages'] if p != page_id})
                        marked.add(page_id)
    return {page_id: {'qa': copied[page_id]} for page_id in copied if page_id in marked}


def qa_result_with_copied_changes(qa_result):
    """A QA result whose change lists hold copies of the changes (so marking them leaves the original untouched)."""
    data = dict(qa_result.get('data') or {})
    for key in ('changes', 'changes_more'):
        if data.get(key):
            data[key] = [dict(change) for change in data[key]]
    return {**qa_result, 'data': data}
