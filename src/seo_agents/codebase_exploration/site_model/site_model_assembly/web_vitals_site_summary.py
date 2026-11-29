"""Finish the Web Vitals part of the site model: budgets and before/after comparison per page, history, site summary.

    attach_web_vitals_analysis(model_pages, web_vitals_site, site, exploration_dir)  -> site['web_vitals']

Per measured page it adds to page['performance']:
    budget       {device: [budget rows]}   (performance_budget_evaluation.py)
    comparison   lab verdicts + field trend against the previous run (performance_history.py)
and returns the site block written to performance.json / performance_history.json:
    field_origin, field_origin_chosen_by, field_history (CrUX History API), budgets_source, history, totals.
"""

from __future__ import annotations

from collections import Counter
from datetime import datetime, timezone

from seo_agents.codebase_exploration.site_model.site_model_assembly.performance_budget_evaluation import evaluate_budgets
from seo_agents.codebase_exploration.site_model.site_model_assembly.performance_history import (compare_page, history_entry,
                                                                                               load_previous_history, updated_history)
from seo_agents.shared.config.performance_budgets import load_performance_budgets

DEVICES = ('mobile', 'desktop')


def attach_web_vitals_analysis(model_pages, web_vitals_site, site, exploration_dir=None, *, run_at=None):
    budgets, budgets_source = load_performance_budgets()
    previous = load_previous_history(exploration_dir) if exploration_dir else None
    previous_runs = list((previous or {}).get('runs') or [])
    totals = Counter()
    for page in model_pages:
        perf = page.get('performance')
        if not isinstance(perf, dict):
            continue
        totals['measured_pages'] += 1
        budget = {device: rows for device in DEVICES if (rows := evaluate_budgets(perf.get(device), device, budgets))}
        if budget:
            perf['budget'] = budget
            totals['budget_exceeded'] += sum(r['status'] == 'exceeded' for rows in budget.values() for r in rows)
        # Baseline = the latest earlier run that measured THIS page (a run without Lighthouse must not erase it).
        baseline = next((run for run in reversed(previous_runs)
                         if any(device in ((run.get('pages') or {}).get(page.get('url')) or {}) for device in DEVICES)), None)
        comparison = compare_page(baseline, page)
        if comparison:
            perf['comparison'] = comparison
            totals['compared_pages'] += comparison['summary'] != 'not-comparable'
            totals['not_comparable_pages'] += comparison['summary'] == 'not-comparable'
            totals['regressed_pages'] += comparison['summary'] in ('regressed', 'mixed')
            totals['improved_pages'] += comparison['summary'] in ('improved', 'mixed')
        field = perf.get('field_data') or {}
        totals['field_' + str(field.get('status') or 'missing')] += 1
    run_at = run_at or datetime.now(timezone.utc).isoformat(timespec='seconds')
    entry = history_entry(model_pages, site, run_at)
    history = updated_history(previous, entry if entry['pages'] else None)  # a run that measured nothing adds no entry
    return {**(web_vitals_site or {}), 'budgets_source': budgets_source, 'budgets': budgets,
            'previous_run_at': previous_runs[-1].get('run_at') if previous_runs else None, 'history': history,
            'totals': dict(totals)}
