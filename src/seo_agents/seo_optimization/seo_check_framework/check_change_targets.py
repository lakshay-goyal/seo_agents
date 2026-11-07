"""Where a check's proposed change goes: the first page-specific edit, the head insertion point, a platform change.

    first_main_edit(ctx, heading)   edit of the first page-specific heading or content block
    add_target(ctx, field)          head insertion point from exploration (never a bare `line: 1` placeholder)
    platform_change(...)            a site-scoped platform_config change (hosting / server settings)
"""

from __future__ import annotations

from seo_agents.exploration_report_reader.head_tag_recipes import matches_shell_file_pattern
from seo_agents.seo_optimization.change_proposals import change_operations


def platform_change(field, current, value, *, where, hosting, rationale, change_id, impact='high'):
    change = change_operations.make_change(None, 'technical', field, current, value, target=change_operations.platform_target(where, hosting), op='platform_config',
                             confidence=0.9, rationale=rationale, impact=impact, change_id_=change_id)
    change['scope'] = 'site'
    return change


def first_main_edit(ctx, *, heading=False):
    """Edit of the first page-specific (non-chrome, non-data-template) heading or block."""
    if heading:
        for h in ctx['heading_records']:
            if h['edit'] and h['in_main'] and not h['data_driven']:
                return h['edit']
    for s in ctx['sections']:
        for b in s['blocks']:
            if b.get('edit') and (b['edit'].get('kind') not in ('json', 'yaml', 'markdown', 'i18n')):
                return b['edit']
    return None


def add_target(ctx, field):
    """Head insertion point from exploration (`add_target`) - a target, never a bare `line: 1` placeholder."""
    target = change_operations.target_of(ctx.get('add_target'), kind='add', placement='before </head>')
    if target is not None and target.get('scope') == 'unknown' and target.get('file'):
        target['scope'] = 'shell' if matches_shell_file_pattern(target['file']) else 'page'
    return target
