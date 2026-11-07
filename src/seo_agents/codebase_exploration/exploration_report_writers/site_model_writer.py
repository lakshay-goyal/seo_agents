"""Write the page-centric site model to disk: index.json, site.json and pages/<page_id>.json."""

from __future__ import annotations

import json
from pathlib import Path

from seo_agents.shared.workflow_support.step_logger import log


def write_model(model, output_dir):
    directory = Path(output_dir)
    (directory / 'pages').mkdir(parents=True, exist_ok=True)
    for stale in (directory / 'pages').glob('*.json'):
        if stale.stem not in model['pages']:
            stale.unlink()
    for pid, page in model['pages'].items():
        (directory / 'pages' / (pid + '.json')).write_text(json.dumps(page, indent=2, ensure_ascii=False, default=str) + '\n')
    (directory / 'site.json').write_text(json.dumps(model['site'], indent=2, ensure_ascii=False, default=str) + '\n')
    (directory / 'index.json').write_text(json.dumps(model['index'], indent=2, ensure_ascii=False, default=str) + '\n')
    log('site model written: ' + str(directory) + ' (' + str(len(model['pages'])) + ' pages)')
    return directory
