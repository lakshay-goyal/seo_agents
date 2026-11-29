"""Sharded exploration output (doc §11): small planner files + per-category shards + lazy evidence.

    seo_reports/exploration/
      manifest.json        schema versions, snapshot sha, framework, hosting, canonical host, lens/degraded banner,
                           output file list (sha, size, role, token estimate), coverage ledger, cost, timings
      summary.json         ranked issues[] -> fact refs + fix target. PLANNER INPUT (<= ~4k tokens)
      site.json            served facts on the canonical host, redirects/rewrites, hosting, deployment config
      entity.json          Person/Organization: name, role, sameAs, email, logo, og:image candidates
      routes.json          [{route_id, url, template, discovered_by, render, head_scope}]
      pages/<route_id>.json head FACTs, headings, content outline, link_ids, image_ids, word/H1 counts
      images.json / links.json   deduplicated, used_on[] route ids, edit pointers
      metadata.json        per route head FACTs + add_target + head recipe for this stack
      structured_data.json present blocks, recommended-but-absent types, insertion target
      performance.json     Web Vitals per route: lab (Lighthouse), field (CrUX), budgets, comparison with the
                           previous run, browser probe; site: field origin, CrUX history, totals; large assets
      performance_history.json  lab medians + field p75 per run (always committed: the next run's baseline)
      keywords.json        top 20 terms per route (served/visible copy only)
      evidence/<ev_id>.json snippets + alternatives for an EDIT; never loaded by default
      schemas/*.schema.json JSON Schema per file (versioned $id)

Rules: compact JSON, null/empty/zero-count omitted, content-hashed ids (r_, img_, lnk_, iss_, ev_), repo-relative
paths only, every EDIT = {kind, file, line, col, pointer, attr, scope, template_n, shared_by, verify, evidence}.

This module does the IO (write_exploration, load_exploration) and holds the ExplorationWriter tool; building the
shards, the manifest and the reference checks lives in exploration_shards/.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
import shutil

from seo_agents.codebase_exploration.exploration_report_writers.report_schema_validation import EXPLORATION_REPORT_SCHEMAS, schema_for, json_schema_errors
from seo_agents.codebase_exploration.exploration_report_writers.exploration_shards.exploration_manifest import build_manifest_shard
from seo_agents.codebase_exploration.exploration_report_writers.exploration_shards.exploration_shard_builder import build_exploration
from seo_agents.codebase_exploration.exploration_report_writers.exploration_shards.shard_json_formatting import drop_empty_values_and_zero_counts, compact_or_indented_json, strip_repository_root_paths, estimated_token_count
from seo_agents.codebase_exploration.exploration_report_writers.exploration_shards.shard_reference_checks import referential_errors
from seo_agents.shared.workflow_support.step_logger import log


def write_exploration(model, out_dir, *, root=None, files=None, exploration_signals=None):
    """Write the sharded exploration layout; returns the manifest dict. Validates every file against its
    JSON Schema and checks referential integrity across shards (problems are recorded in manifest.json)."""
    directory = Path(out_dir)
    roots = [str(Path(root).resolve()), str(root)] if root else []
    roots += [str(directory.parent.parent.resolve())] if root is None else []
    shards, evidence, builder = build_exploration(model, files=files, exploration_signals=exploration_signals,
                                                  roots=[r for r in roots if len(r) > 1])
    schema_errors = []
    for name, shard in shards.items():
        schema = schema_for(name)
        if schema:
            schema_errors += [f'{name}{e}' for e in json_schema_errors(shard, schema)]
    ref_errors = referential_errors(shards, set(evidence))
    if directory.exists():
        for sub in ('pages', 'evidence', 'schemas'):
            shutil.rmtree(directory / sub, ignore_errors=True)
    for sub in ('pages', 'evidence', 'schemas'):
        (directory / sub).mkdir(parents=True, exist_ok=True)
    listed = []

    def put(name, obj, role, indent=None):
        text = compact_or_indented_json(obj, indent) + '\n'
        (directory / name).write_text(text)
        listed.append({'path': name, 'sha256': hashlib.sha256(text.encode()).hexdigest()[:16], 'bytes': len(text.encode()),
                       'tokens': estimated_token_count(text), 'role': role})
    for name, shard in sorted(shards.items()):
        role = 'planner' if name in {'summary.json', 'routes.json'} else 'page' if name.startswith('pages/') else 'shard'
        put(name, shard, role, 1 if role == 'planner' else None)
    for name, schema in EXPLORATION_REPORT_SCHEMAS.items():
        put(f'schemas/{name}.schema.json', schema, 'schema', 1)
    for ev, record in evidence.items():
        (directory / 'evidence' / (ev + '.json')).write_text(compact_or_indented_json(record) + '\n')
    served = (model['site'].get('serve') or {}).get('mode') or 'source-only'
    measured = (model['site'].get('coverage') or {}).get('measured') or 0
    lens = {'mode': served, 'measured_routes': measured, 'degraded': not measured,
            'banner': None if measured else ('DEGRADED: source-only. Nothing was served or rendered, so values are what the '
                                              'source declares (conditionals, mapped lists and runtime data are not observed). '
                                              'Treat every fact as a lead; re-run with --site-url or --build.')}
    data = drop_empty_values_and_zero_counts(strip_repository_root_paths(build_manifest_shard(builder, listed, schema_errors, ref_errors, lens), roots))
    schema_errors += [f'manifest.json{e}' for e in json_schema_errors(data, EXPLORATION_REPORT_SCHEMAS['manifest'])]
    data.setdefault('validation', {})['schema_errors'] = schema_errors[:50]
    (directory / 'manifest.json').write_text(compact_or_indented_json(data, 1) + '\n')
    log(f'exploration output written: {directory} ({len(builder.pages)} routes, {len(shards)} files, {len(evidence)} evidence, '
        f'{len(schema_errors)} schema / {len(ref_errors)} reference errors)')
    return data


def load_exploration_planner_view(directory, *, include=None):
    """Load the planner view (manifest + summary + routes) and, optionally, named shards ('links.json', 'pages/r_x.json').
    Evidence is never loaded here; read evidence/<ev_id>.json on demand."""
    directory = Path(directory)
    data = {}
    for name in ['manifest.json', 'summary.json', 'routes.json'] + list(include or []):
        path = directory / name
        if path.exists():
            data[name] = json.loads(path.read_text())
    return data


class ExplorationWriter:
    """Tool: write / read the sharded seo_reports/exploration/ output (manifest, summary, shards, evidence)."""

    name = 'exploration_writer'

    def write(self, model, out_dir, *, root=None, files=None, exploration_signals=None):
        return write_exploration(model, out_dir, root=root, files=files, exploration_signals=exploration_signals)

    def load(self, directory, *, include=None):
        return load_exploration_planner_view(directory, include=include)
