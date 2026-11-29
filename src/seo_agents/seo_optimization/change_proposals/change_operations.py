"""Where a change goes (edit targets and their scope), advice items and client inputs; plus ChangeOperations, the
tool that exposes every change operation of the stage.

    target_of(field or edit)   exploration FIELD RECORD ({value, edit, confidence}) or bare edit -> a change target
    infer_scope(edit)          literal | data | template | layout | shell | platform | unknown
    verified_edit(edit)        did exploration ground this edit location?
    advice(...)                one advice item (guidance that is not a single edit)
    client_input(...)          one fact only the owner can supply

The change proposal itself (make_change, platform_change), its status lifecycle (scope gate, consolidation) and what
every change field means are in page_change_proposals.py and change_field_meanings.py; ChangeOperations exposes them
next to the target operations here.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
import hashlib

from seo_agents.exploration_report_reader import head_tag_recipes
from seo_agents.seo_optimization.change_proposals.change_field_meanings import is_head_field, is_page_specific
from seo_agents.seo_optimization.change_proposals.page_change_proposals import (PLACEHOLDER_LINE, change_id, consolidate,
                                                                               gate, make_change, platform_change,
                                                                               platform_target, recipe_target,
                                                                               reference_problems)
from seo_agents.shared.exploration_contract.page_field_record import (DATA_DRIVEN_EDIT_KINDS, DATA_OR_TRANSLATION_EDIT_KINDS,
                                                                       EDIT_KIND_LITERAL, EDIT_KIND_PROP, UNLOCATED_EDIT_KINDS,
                                                                       field_confidence, is_field_record)
from seo_agents.shared.workflow_support.ordered_rule_chain import first_matching_rule


# ------------------------------------------------------------------ targets
@dataclass(frozen=True)
class EditScopeRule:
    """One rule: matches(edit, kind, file) -> truthy when the edit target has `scope`."""

    scope: str
    matches: Callable[[dict, object, object], object]


EDIT_SCOPE_RULES_IN_PRIORITY_ORDER = (
    EditScopeRule('platform', matches=lambda edit, kind, file: kind == 'platform'),
    EditScopeRule('data', matches=lambda edit, kind, file: (edit.get('template') or edit.get('composed_from'))
                  and kind in DATA_OR_TRANSLATION_EDIT_KINDS),
    EditScopeRule('template', matches=lambda edit, kind, file: edit.get('template') or edit.get('composed_from')),
    EditScopeRule('data', matches=lambda edit, kind, file: kind in DATA_DRIVEN_EDIT_KINDS),
    EditScopeRule('shell', matches=lambda edit, kind, file: file and head_tag_recipes.matches_shell_file_pattern(file)),
    EditScopeRule('literal', matches=lambda edit, kind, file: kind in (EDIT_KIND_LITERAL, EDIT_KIND_PROP)),
)


def infer_scope(edit):
    """literal | data | template | layout | shell | platform | unknown (explicit exploration scope wins; otherwise
    EDIT_SCOPE_RULES_IN_PRIORITY_ORDER: the first matching rule names the scope; no match -> 'unknown')."""
    if not edit:
        return 'unknown'
    scope = edit.get('scope')
    if isinstance(scope, str) and scope:
        return scope.split('(')[0]
    kind = edit.get('kind')
    file = edit.get('file')
    rule = first_matching_rule(EDIT_SCOPE_RULES_IN_PRIORITY_ORDER, edit, kind, file)
    return rule.scope if rule else 'unknown'


def verified_edit(edit, confidence=None):
    """Concrete only when exploration grounded it (verify == 'grounded'), or for older output: confident, not a
    placeholder (line 1 / computed / add) and with a file."""
    if not edit or not edit.get('file'):
        return False
    verify = edit.get('verify')
    if verify is not None:
        return verify == 'grounded'
    if edit.get('kind') in UNLOCATED_EDIT_KINDS:
        return False
    if edit.get('line') in (None, PLACEHOLDER_LINE) and not edit.get('pointer'):
        return False
    return (confidence if confidence is not None else edit.get('confidence') or 0) >= 0.8


def target_of(field_or_edit=None, *, confidence=None, placement=None, attr=None, scope=None, kind=None):
    """Exploration FIELD RECORD ({value, edit, confidence}) or bare EDIT REFERENCE -> change target."""
    if is_field_record(field_or_edit):
        confidence = field_confidence(field_or_edit) if confidence is None else confidence
        edit = field_or_edit.get('edit')
    else:
        edit = field_or_edit
    if not isinstance(edit, dict) or not edit:
        return None
    template = edit.get('template') if isinstance(edit.get('template'), dict) else None
    target = {
        'file': edit.get('file'), 'pointer': edit.get('pointer'), 'line': edit.get('line'), 'col': edit.get('col'),
        'end_col': edit.get('end_col'), 'attr': attr or edit.get('attr'), 'kind': kind or edit.get('kind'),
        'scope': scope or infer_scope(edit), 'shared_by': list(edit.get('shared_by') or []),
        'template_n': edit.get('template_n'), 'confidence': confidence if confidence is not None else edit.get('confidence'),
        'verified': verified_edit(edit, confidence),
    }
    if edit.get('via'):
        target['via'] = edit['via']
    if template:
        target['template'] = {k: template.get(k) for k in ('file', 'line', 'col') if template.get(k) is not None}
    if placement:
        target['placement'] = placement
    if edit.get('anchor') and kind == 'add':
        target['anchor'] = edit['anchor']
    target['key'] = target_key(target)
    return {k: v for k, v in target.items() if v not in (None, [], '')} | {'verified': target['verified']}


def target_key(target):
    if not target or not target.get('file'):
        return None
    if target.get('pointer'):
        return f"{target['file']}#{target['pointer']}" + (f"@{target['attr']}" if target.get('attr') else '')
    key = f"{target['file']}:{target.get('line') or 0}:{target.get('col') or 0}"
    return key + (f"@{target['attr']}" if target.get('attr') else '')


# ------------------------------------------------------------------ advice and client inputs
def advice(ctx, check, topic, text, *, impact='medium', evidence=None, extra=None):
    item = {'id': 'adv_' + hashlib.sha1(((ctx or {}).get('page_id', 'site') + '|' + check + '|' + topic).encode()).hexdigest()[:10],
            'check': check, 'topic': topic, 'advice': text, 'impact': impact}
    if evidence:
        item['evidence'] = evidence
    if extra:
        item.update(extra)
    return item


def client_input(ctx, needed, *, change=None, field=None):
    seed = (ctx or {}).get('page_id', 'site') + '|' + str(change) + '|' + needed
    return {'id': 'inp_' + hashlib.sha1(seed.encode()).hexdigest()[:10], 'needed': needed, 'change': change, 'field': field}


class ChangeOperations:
    """Tool: build, target, gate, dedup and consolidate atomic change proposals (set_text, set_attr, set_json, ...)."""

    infer_scope = staticmethod(infer_scope)
    verified_edit = staticmethod(verified_edit)
    target_of = staticmethod(target_of)
    target_key = staticmethod(target_key)
    platform_target = staticmethod(platform_target)
    platform_change = staticmethod(platform_change)
    change_id = staticmethod(change_id)
    make_change = staticmethod(make_change)
    advice = staticmethod(advice)
    client_input = staticmethod(client_input)
    is_head_field = staticmethod(is_head_field)
    is_page_specific = staticmethod(is_page_specific)
    recipe_target = staticmethod(recipe_target)
    gate = staticmethod(gate)
    reference_problems = staticmethod(reference_problems)
    consolidate = staticmethod(consolidate)
