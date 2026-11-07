"""manifest.json: schema versions, framework, hosting, lens / degraded banner, coverage, validation, file list, cost."""

from __future__ import annotations

from collections import Counter
from datetime import datetime, timezone

from seo_agents.codebase_exploration.exploration_report_writers.report_schema_validation import EXPLORATION_SCHEMA_VERSION, EXPLORATION_REPORT_SCHEMAS


def build_manifest_shard(builder, files, schema_errors, ref_errors, lens):
    """manifest.json: versions, lens banner, field coverage counts, validation errors and the shard file list."""
    site = builder.site
    fp = site.get('framework') or {}
    ledger = (site.get('coverage') or {}).get('ledger') or {}
    by_field = {}
    for row in ledger.values():
        for field, state in (row or {}).items():
            by_field.setdefault(field, Counter())[state] += 1
    absent = Counter()
    for page in builder.pages:
        for key in ('title', 'description', 'canonical', 'robots', 'lang', 'viewport'):
            if not (page['head'].get(key) or {}).get('value'):
                absent[key] += 1
    usage = site.get('model_usage') or {}
    return {
        'schema': EXPLORATION_SCHEMA_VERSION, 'schemas': {name: s['$id'] for name, s in EXPLORATION_REPORT_SCHEMAS.items()},
        'generated_at': datetime.now(timezone.utc).isoformat(timespec='seconds'), 'snapshot_sha256': site.get('snapshot_sha256'),
        'framework': {k: fp.get(k) for k in ('primary', 'family', 'version', 'router', 'renderer', 'package_manager')} |
                     {'candidates': [c.get('name') for c in fp.get('candidates') or []][:5]},
        'hosting': site.get('hosting'), 'canonical_host': site.get('canonical_host'), 'lens': lens,
        'coverage': {'routes': len(builder.pages), 'measured': (site.get('coverage') or {}).get('measured'),
                     'source_only': (site.get('coverage') or {}).get('source_only'),
                     'fields': {f: dict(c) for f, c in by_field.items()}, 'absent': dict(absent)},
        'validation': {'site_model_issues': (site.get('validation') or {}).get('issue_count'),
                       'edit_verification': (site.get('validation') or {}).get('edit_verification'),
                       'schema_errors': schema_errors[:50], 'ref_errors': ref_errors[:50]},
        'gap_workers': {k: (site.get('gap_workers') or {}).get(k) for k in ('status', 'total', 'resolved', 'applied', 'escalated_to_mid')},
        'model_usage': {k: usage.get(k) for k in ('calls', 'input_tokens', 'output_tokens', 'cost_usd')},
        'timings': site.get('timings'), 'evidence_files': len(builder.evidence.records),
        'files': files,
        'read_order': ['manifest.json', 'summary.json', 'routes.json', 'one shard per task', 'evidence/<ev_id>.json only if needed'],
    }
