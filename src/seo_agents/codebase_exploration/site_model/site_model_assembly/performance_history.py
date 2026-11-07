"""Performance history across pipeline runs: the before/after evidence for every fix.

The pipeline never edits client code; a human applies the approved proposals. The NEXT run is therefore the "after"
measurement. Each run appends a compact entry (lab medians + run values per page and device, field p75s, the source
snapshot hash) to seo_reports/exploration/performance_history.json. That file is always committed with the reports
PR, so the next run finds it in the clone (the same mechanism as the off-page ledger).

    load_previous_history(exploration_dir)        {'runs': [...]} or None
    history_entry(model_pages, site, run_at)      this run's entry
    compare_page(previous_entry, page)            per device / metric verdicts for one page (lab + field)
    updated_history(previous, entry)              previous runs + this one, capped at MAX_HISTORY_RUNS

Verdicts (lab):
    regressed / improved                    change beyond the noise floor AND run ranges do not overlap
    possible-regression / possible-improvement  beyond the floor but the ranges overlap: re-measure
    unchanged                               within the noise floor
    not-comparable (summary)                no device has lab data from the same source in both runs
One run per side never confirms (no spread to compare); the lab source (CLI vs PSI, Lighthouse major) must match.
Field (CrUX) changes are reported as a trend only: a 28-day rolling p75 moves slowly after a deploy, so it never
confirms or rejects a single change by itself.
"""

from __future__ import annotations

import json
from pathlib import Path

from seo_agents.shared.config.performance_budgets import REGRESSION_NOISE_FLOOR, REGRESSION_RELATIVE_FLOOR

HISTORY_FILE = 'performance_history.json'
HISTORY_SCHEMA = 1
MAX_HISTORY_RUNS = 20
DEVICES = ('mobile', 'desktop')  # every tracked metric is lower-is-better (faster / more stable)


def load_previous_history(exploration_dir):
    """The history committed by an earlier run, or None (first run, unreadable or another schema)."""
    path = Path(exploration_dir) / HISTORY_FILE
    try:
        data = json.loads(path.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return None
    if not isinstance(data, dict) or data.get('schema') != HISTORY_SCHEMA or not isinstance(data.get('runs'), list):
        return None
    return data


def lab_snapshot(lab):
    if not isinstance(lab, dict) or lab.get('status') not in ('success', 'partial'):
        return None
    return {'metrics': lab.get('metrics') or {}, 'runs': lab.get('metric_runs') or {},
            'total_bytes': lab.get('total_byte_weight'), 'tool': lab.get('tool'), 'source': lab_source(lab)}


def lab_source(lab):
    """What produced the lab numbers: 'cli' or 'psi', the Lighthouse major and the throttling method. Runs from different
    sources are not comparable (PSI runs on Google's machines; Lighthouse 12 and 13 differ)."""
    major = str(lab.get('tool') or '').replace('lighthouse', '').strip().split('.')[0] or None
    return {'runner': 'psi' if 'PageSpeed' in str(lab.get('method') or '') else 'cli', 'lighthouse_major': major,
            'throttling': lab.get('throttling')}


def field_snapshot(field):
    """{device: {'p75': {...}, 'scope', 'last_date'}} from a page's field_data block."""
    out = {}
    for device in DEVICES:
        record = (field or {}).get(device) if isinstance(field, dict) else None
        if isinstance(record, dict) and record.get('metrics'):
            out[device] = {'p75': {k: v.get('p75') for k, v in record['metrics'].items()}, 'scope': record.get('scope'),
                           'last_date': (record.get('collection_period') or {}).get('last_date')}
    return out or None


def history_entry(model_pages, site, run_at):
    pages = {}
    for page in model_pages:
        perf = page.get('performance')
        if not isinstance(perf, dict):
            continue
        row = {device: lab_snapshot(perf.get(device)) for device in DEVICES}
        row = {k: v for k, v in row.items() if v}
        field = field_snapshot(perf.get('field_data'))
        if field:
            row['field'] = field
        if row:
            pages[page['url']] = row
    return {'run_at': run_at, 'snapshot_sha256': site.get('snapshot_sha256'), 'pages': pages}


def lab_verdict(key, before, after):
    """One metric's verdict between two lab snapshots (see the module docstring)."""
    old, new = (before.get('metrics') or {}).get(key), (after.get('metrics') or {}).get(key)
    if not isinstance(old, (int, float)) or not isinstance(new, (int, float)):
        return None
    delta = new - old
    floor = max(REGRESSION_NOISE_FLOOR.get(key, 0), abs(old) * REGRESSION_RELATIVE_FLOOR)
    row = {'metric': key, 'previous': old, 'current': new, 'delta': round(delta, 4 if key == 'cls' else 1), 'noise_floor': round(floor, 4)}
    if abs(delta) <= floor:
        return {**row, 'status': 'unchanged'}
    old_runs = [v for v in (before.get('runs') or {}).get(key) or [old] if isinstance(v, (int, float))]
    new_runs = [v for v in (after.get('runs') or {}).get(key) or [new] if isinstance(v, (int, float))]
    worse = delta > 0
    # One run per side (PSI, or failed siblings) shows no run-to-run spread, so it never "confirms" anything.
    enough_runs = len(old_runs) >= 2 and len(new_runs) >= 2
    separated = enough_runs and (min(new_runs) > max(old_runs) if worse else max(new_runs) < min(old_runs))
    row['runs_compared'] = [len(old_runs), len(new_runs)]
    if worse:
        return {**row, 'status': 'regressed' if separated else 'possible-regression'}
    return {**row, 'status': 'improved' if separated else 'possible-improvement'}


def compare_page(previous_entry, page):
    """{'previous_run_at', 'same_source', devices: {device: [verdicts]}, 'field_trend'?} or None."""
    if not isinstance(previous_entry, dict):
        return None
    before = (previous_entry.get('pages') or {}).get(page['url'])
    perf = page.get('performance') if isinstance(page.get('performance'), dict) else {}
    if not before or not perf:
        return None
    devices, not_comparable = {}, {}
    for device in DEVICES:
        old, new = before.get(device), lab_snapshot(perf.get(device))
        if old and new and old.get('source') and old['source'] != new['source']:
            not_comparable[device] = {'previous': old['source'], 'current': new['source']}
            continue
        if old and new:
            verdicts = [v for v in (lab_verdict(k, old, new) for k in sorted(set(old.get('metrics') or {}) | set(new['metrics'])))
                        if v and v['metric'] != 'tti_ms']
            if verdicts:
                devices[device] = verdicts
    out = {'previous_run_at': previous_entry.get('run_at'), 'devices': devices, 'same_source': not not_comparable}
    if not_comparable:
        out['not_comparable'] = not_comparable
    statuses = {v['status'] for rows in devices.values() for v in rows}
    out['summary'] = 'not-comparable' if not devices else ('mixed' if {'regressed', 'improved'} <= statuses else 'regressed' if 'regressed' in statuses
                      else 'improved' if 'improved' in statuses else 'noisy' if statuses & {'possible-regression', 'possible-improvement'}
                      else 'unchanged')
    old_field, new_field = before.get('field') or {}, field_snapshot(perf.get('field_data')) or {}
    trend = {}
    for device in DEVICES:
        if device in old_field and device in new_field and old_field[device].get('last_date') != new_field[device].get('last_date') \
                and old_field[device].get('scope') == new_field[device].get('scope'):  # url vs origin p75 is no trend
            trend[device] = {k: {'previous': old_field[device]['p75'].get(k), 'current': v}
                             for k, v in new_field[device]['p75'].items() if old_field[device]['p75'].get(k) is not None}
    if trend:
        out['field_trend'] = {**trend, 'note': 'CrUX p75 over rolling 28 days: a deploy shows up gradually, so this '
                                               'is a trend, not proof that one change worked.'}
    return out


def updated_history(previous, entry):
    """Previous runs + `entry` (skipped when None), capped at MAX_HISTORY_RUNS."""
    runs = list((previous or {}).get('runs') or []) + ([entry] if entry else [])
    return {'schema': HISTORY_SCHEMA, 'runs': runs[-MAX_HISTORY_RUNS:],
            'how_to_read': 'One entry per pipeline run (newest last): lab medians and run values per page URL and '
                           'device, plus CrUX field p75s. snapshot_sha256 changes when the source code changed.'}
