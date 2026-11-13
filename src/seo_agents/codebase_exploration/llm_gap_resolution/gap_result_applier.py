"""Apply a resolved gap-worker answer to the page model: edit kind, file/line/col derived in code from the candidate.

apply_gap_answer_to_page() looks the task kind up in GAP_RESULT_APPLIERS_BY_TASK_KIND (one named applier per kind).
"""

from __future__ import annotations

import re

from seo_agents.codebase_exploration.llm_gap_resolution.gap_answer_validation import GAP_ANSWER_EDIT_KINDS, EEAT_KEYS
from seo_agents.codebase_exploration.llm_gap_resolution.gap_task_prompts import GAP_TASK_PROMPT_LIMITS
from seo_agents.codebase_exploration.llm_gap_resolution.gap_task_solver import suggested_urls
from seo_agents.shared.exploration_contract.page_field_record import (EDIT_KIND_CMS, EDIT_KIND_COMPUTED, EDIT_KIND_I18N,
                                                                       EDIT_KIND_JSON, EDIT_KIND_LITERAL, EDIT_KIND_MARKDOWN,
                                                                       EDIT_KIND_TOML, EDIT_KIND_YAML)

# ---------------------------------------------------------------- application
def _page_item(page, pointer):
    """Lenient page lookup by a slash path (no RFC 6901 unescaping); None when a step is missing."""
    parts = pointer.strip('/').split('/')
    target = page
    for part in parts:
        target = target[int(part)] if isinstance(target, list) else target.get(part) if isinstance(target, dict) else None
        if target is None:
            return None
    return target


DATA_SUFFIX = {'json': EDIT_KIND_JSON, 'yml': EDIT_KIND_YAML, 'yaml': EDIT_KIND_YAML, 'toml': EDIT_KIND_TOML, 'md': EDIT_KIND_MARKDOWN,
               'mdx': EDIT_KIND_MARKDOWN, 'po': EDIT_KIND_I18N}


def derive_kind(file, code):
    """Edit kind for a chosen source line, from the file and the line itself (never from the model)."""
    suffix = (file or '').rsplit('.', 1)[-1].lower()
    if re.search(r'(?:^|/)(?:locales?|i18n|lang|messages|translations)/', file or '') and suffix in {'json', 'yml', 'yaml', 'po'}:
        return EDIT_KIND_I18N
    if suffix in DATA_SUFFIX:
        return DATA_SUFFIX[suffix]
    return EDIT_KIND_LITERAL if re.search(r'''(['"`])[^'"`{}$]{2,}\1''', code or '') else EDIT_KIND_COMPUTED


def _apply_attribute_value(task, result, page, answer, method):
    """attribute_value: the chosen candidate becomes the field's edit pointer (kind/file/line/col from the candidate)."""
    item = _page_item(page, task['field'])
    if item is None or answer['candidate'] == 'none':
        return False
    chosen = next(c for c in task['packet']['candidates'] if c['id'] == answer['candidate'])
    full = next((c for c in task.get('_candidates') or [] if c.get('id') == chosen['id']), chosen)
    kind = full.get('kind') if full.get('kind') in GAP_ANSWER_EDIT_KINDS else EDIT_KIND_LITERAL
    edit = {k: full[k] for k in ('file', 'line', 'col', 'end_line', 'end_col', 'pointer', 'i18n_key', 'attr', 'in_loop',
                                 'template_n', 'data_source', 'scope', 'shared', 'shared_by') if full.get(k) is not None}
    item['edit'] = {'kind': kind, **edit, 'resolved_by': method, 'reason': (answer.get('reason') or '')[:GAP_TASK_PROMPT_LIMITS['REASON_MAX']],
                    'verify': 'heuristic' if kind == EDIT_KIND_COMPUTED else 'grounded'}
    item['confidence'] = 0.8 if kind != EDIT_KIND_COMPUTED else 0.6
    item.pop('candidates', None)
    item.pop('gap', None)
    return True


def _apply_explain_computed(task, result, page, answer, method):
    """explain_computed: the chosen source line explains a computed head value (else the gap stays, with a reason)."""
    item = page['head'][task['field'].rsplit('/', 1)[-1]]
    line = next((l for l in task['packet']['lines'] if l['id'] == answer['line_id']), None)
    if line is None:
        item['gap'] = 'computed-unexplained'  # keep the existing (real) expression location; do not relabel it
        item['gap_reason'] = (answer.get('reason') or '')[:GAP_TASK_PROMPT_LIMITS['REASON_MAX']]
        return False
    kind = EDIT_KIND_CMS if answer.get('origin') == 'runtime' else derive_kind(line['file'], line['code'])
    item['edit'] = {'kind': kind, 'file': line['file'], 'line': line['line'], 'resolved_by': method,
                    'via': (answer.get('value_source') or '')[:GAP_TASK_PROMPT_LIMITS['VALUE_SOURCE_MAX']],
                    'verify': 'grounded' if kind != EDIT_KIND_COMPUTED and item.get('value') and str(item['value']).casefold() in line['code'].casefold() else 'heuristic'}
    item['confidence'] = max(item.get('confidence') or 0, 0.7)
    item.pop('gap', None)
    return True


def _apply_topic_intent(task, result, page, answer, method):
    """topic_intent: primary topic, intent and model-suggested candidate queries on page['keywords']."""
    page['keywords'].update(topic=answer['primary_topic'] or None, intent=answer['intent'],
                            candidate_queries={'kind': 'candidate_queries', 'values': answer['candidate_queries'],
                                               'grounded_in': 'page title/description/headings/copy',
                                               'note': 'model-suggested from page text; not search-volume data'},
                            topic_method=method, topic_agreement=result.get('agreement'))
    return True


def _apply_eeat_classify(task, result, page, answer, method):
    """eeat_classify: the E-E-A-T assessment (enum answers + evidence ids) on page['eeat_assessment']."""
    page['eeat_assessment'] = {**{k: answer[k] for k in EEAT_KEYS},
                               'evidence_ids': answer.get('evidence_ids', []), 'method': method, 'agreement': result.get('agreement'),
                               'reason': (answer.get('reason') or '')[:GAP_TASK_PROMPT_LIMITS['REASON_MAX']],
                               'limitations': ['candidate harvest patterns are English-only']}
    return True


def _apply_enumerate_instances(task, result, page, answer, method):
    """enumerate_instances: concrete URLs of a dynamic route from the chosen data group (page['instances_suggested'])."""
    if answer['group'] == 'none':
        return False
    group = next(g for g in task['_groups'] if g['id'] == answer['group'])
    urls = result.get('instances_suggested')
    if urls is None:
        urls = suggested_urls(page['route'], group)
    page['instances_suggested'] = {'urls': urls, 'source': {'file': group['file'], 'pointer_pattern': group['pointer_pattern']},
                                   'method': method}
    return True


# Registry: gap task kind -> the function that writes its resolved answer onto the page model. The one place to add
# a task kind (Open/Closed); an unknown kind applies nothing.
GAP_RESULT_APPLIERS_BY_TASK_KIND = {
    'attribute_value': _apply_attribute_value,
    'explain_computed': _apply_explain_computed,
    'topic_intent': _apply_topic_intent,
    'eeat_classify': _apply_eeat_classify,
    'enumerate_instances': _apply_enumerate_instances,
}


def apply_gap_answer_to_page(task, result, page, ctx):
    """Write a resolved gap answer onto `page` with the applier registered for task['task']; True when applied."""
    answer = result['answer']
    method = 'llm:' + str(result['tier'])
    applier = GAP_RESULT_APPLIERS_BY_TASK_KIND.get(task['task'])
    if applier is None:
        return False
    return applier(task, result, page, answer, method)
