"""Run one model-written extractor script in the isolated worker subprocess and return its report.

execute_script() validates the script (script_policy.py), builds the JSON payload (files, assets and, for a
four-argument `extract`, routes + the compact element index), runs script_worker.py with `python -I -B`, an empty
environment and a time limit, and turns every failure into a bounded ValueError.
Part of the DEPRECATED opt-in path (SEO_RUN_LLM_AGENTS=1).
"""

import json
from pathlib import Path
import subprocess
import sys

from seo_agents.codebase_exploration.deprecated_llm_category_extractors.sandboxed_script.script_policy import entry_arity, validate_script

SCRIPT_WORKER = Path(__file__).parent / 'script_worker.py'  # isolated subprocess (python -I)


def execute_script(source, snapshot, timeout=12, *, routes=None, index=None):
    """Validate `source`, run it in the worker subprocess on the snapshot and return its report (ValueError on any failure)."""
    tree = validate_script(source)
    payload = {'source': source, 'files': snapshot['files'], 'assets': snapshot['assets']}
    if entry_arity(tree) == 4:
        payload['routes'] = routes or []
        payload['index'] = index if index is not None else {}
    payload = json.dumps(payload, ensure_ascii=False)
    if len(payload.encode()) > 64_000_000:
        raise ValueError('Worker input exceeds 64 MB budget; reduce snapshot scope')
    try:
        process = subprocess.run(
            [sys.executable, '-I', '-B', str(SCRIPT_WORKER)],
            input=payload, text=True, capture_output=True, timeout=timeout,
            env={}, cwd=SCRIPT_WORKER.parent,
        )
    except subprocess.TimeoutExpired as error:
        raise ValueError('Extractor exceeded execution time limit') from error
    if process.returncode:
        raise ValueError('Extractor trial failed: ' + (process.stderr[:2000] or 'worker resource limit exceeded'))
    try:
        output = json.loads(process.stdout)
        report = output['report']
        if isinstance(report, dict) and isinstance(report.get('extraction'), dict):
            report['extraction']['script_access'] = {'files': output['accessed_files'],
                'html_parsing': output['html_parsing']}
        return report
    except (ValueError, RecursionError) as error:
        raise ValueError('Extractor did not return valid JSON') from error
