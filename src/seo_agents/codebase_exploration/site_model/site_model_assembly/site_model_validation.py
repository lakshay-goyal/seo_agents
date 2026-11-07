"""Validate the assembled pages: field shapes, edit grounding (`verify` on every EDIT) and the coverage ledger."""

from __future__ import annotations

from collections import Counter

from seo_agents.codebase_exploration.site_model.site_model_assembly.edit_verification import verify_edit
from seo_agents.codebase_exploration.site_model.site_model_assembly.page_edit_pointers import page_edits

VALUE_EXTRACTION_METHODS = {'rendered', 'raw-html', 'source-literal', 'source-expression', 'source-i18n', 'front-matter', 'none', 'llm'}


def performance_state(performance):
    """measured | partial | field-only | failed | unavailable | gap, from one page's Lighthouse/PSI + CrUX result."""
    if not performance:
        return 'gap'
    status = performance.get('status')
    if status in {'unavailable', 'failed', 'partial', 'field-only'}:
        return status
    if status == 'success':
        return 'measured'
    states = [(performance.get(f) or {}).get('status') for f in ('mobile', 'desktop')]
    if any(s == 'success' for s in states):
        return 'measured' if all(s == 'success' for s in states) else 'partial'
    return 'failed'


def validate_model(pages, files):
    """Schema + grounding (every EDIT gets `verify`) + coverage ledger. Problems are recorded, never hidden."""
    issues = []
    ledger = {}
    verify_counts = Counter()
    for page in pages:
        for pointer, item, value_key, edit_key in page_edits(page):
            edit = item.get(edit_key)
            if not isinstance(edit, dict):
                continue
            if edit_key == 'edit' and item.get('method') and item['method'] not in VALUE_EXTRACTION_METHODS:
                issues.append({'page': page['id'], 'pointer': pointer, 'issue': 'unknown method ' + str(item['method'])})
            value = item.get(value_key) if value_key else None
            if pointer.startswith('/links/out/') and edit_key == 'edit':
                # A link's edit points at the element: its href or its anchor text must be there.
                state, reason = verify_edit(files, dict(edit), value)
                if state == 'failed' and item.get('anchor'):
                    value = item['anchor']
            state, reason = verify_edit(files, edit, value)
            if state is None:
                continue
            edit['verify'] = state
            verify_counts[state] += 1
            if state == 'failed':
                issues.append({'page': page['id'], 'pointer': pointer, 'issue': reason, 'edit': {k: edit.get(k) for k in ('kind', 'file', 'line')}})
                if edit_key == 'edit' and value_key:
                    item['grounding'] = 'failed: ' + reason
                    item['confidence'] = min(item.get('confidence') or 0, 0.3)
        for index, heading in enumerate(page['headings']):
            if heading['level'] not in range(1, 7):
                issues.append({'page': page['id'], 'pointer': f'/headings/{index}', 'issue': 'invalid level'})
        measured = page['rendering']['method'] == 'measured'
        state = 'measured' if measured else 'source-only'
        ledger[page['id']] = {
            'head': state, 'headings': state, 'links': state, 'images': state,
            'performance': performance_state(page.get('performance')),
            'rendering': 'measured' if page['rendering'].get('js_dependent') is not None else 'gap',
            'attribution': 'complete' if all((h.get('edit') or {}).get('verify') == 'grounded' for h in page['headings'])
                           else 'partial',
        }
    return {'issues': issues[:500], 'issue_count': len(issues), 'coverage_ledger': ledger,
            'edit_verification': dict(verify_counts),
            'checks': ['schema (field shapes, enums)', 'grounding (value at/near cited line; placeholders rejected)',
                       'lens agreement (attribution.py)', 'coverage ledger (url x field state, failures kept)']}
