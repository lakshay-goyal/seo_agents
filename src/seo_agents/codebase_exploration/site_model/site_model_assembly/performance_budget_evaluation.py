"""Check one page's lab measurement against the performance budgets (shared/config/performance_budgets.py).

    resource_totals(lab)                        {'script_bytes': .., 'image_bytes': .., 'total_requests': ..}
    evaluate_budgets(lab, device, budgets)      [{'metric', 'budget', 'value', 'status', 'runs'?}] (exceeded ones first)

Status per budget:
    within           median (or byte total) is under the budget
    exceeded         over budget in EVERY run of at least two (or a byte total, which does not vary run to run)
    exceeded-noisy   the median is over but a run was under, or there was only one run: re-measure before acting
"""

from __future__ import annotations

from seo_agents.shared.config.performance_budgets import RESOURCE_TYPES


def resource_totals(lab):
    """Transfer bytes per resource type (Lighthouse resource-summary) as budget keys."""
    summary = (lab or {}).get('resource_summary') or {}
    totals = {}
    for resource_type in RESOURCE_TYPES:
        row = summary.get(resource_type) or {}
        if isinstance(row.get('transfer_bytes'), (int, float)):
            totals[resource_type + '_bytes'] = row['transfer_bytes']
    if isinstance((summary.get('total') or {}).get('requests'), (int, float)):
        totals['total_requests'] = summary['total']['requests']
    return totals


def evaluate_budgets(lab, device, budgets):
    """Budget rows for one device's lab record; [] when there is no lab data."""
    if not isinstance(lab, dict) or lab.get('status') not in ('success', 'partial'):
        return []
    limits = (budgets or {}).get(device) or {}
    metrics, runs, totals = lab.get('metrics') or {}, lab.get('metric_runs') or {}, resource_totals(lab)
    rows = []
    for key, budget in limits.items():
        if key in metrics:
            value, values = metrics[key], [v for v in runs.get(key) or [] if isinstance(v, (int, float))]
            if value <= budget:
                status = 'within'
            else:
                status = 'exceeded' if len(values) >= 2 and min(values) > budget else 'exceeded-noisy'
            rows.append({'metric': key, 'budget': budget, 'value': value, 'status': status, 'runs': values or None})
        elif key in totals:
            rows.append({'metric': key, 'budget': budget, 'value': totals[key],
                         'status': 'exceeded' if totals[key] > budget else 'within'})
    rows.sort(key=lambda r: (r['status'] == 'within', r['metric']))
    return rows
