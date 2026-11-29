"""AgentRunRecordLoader: read a run folder back into an AgentRunRecord.

A run folder (<SEO_RUN_LOG_DIR>/<run_id>/) holds:

    agent_run_log.jsonl    one AgentRunEvent per line (written by JsonlFileLogSink)
    run_manifest.json      optional: {'run_id', 'reports_dir', 'pipeline_state'} written by the evaluation step
    seo_reports/           optional: a copy of the reports (SEO_EVAL_KEEP_REPORTS=1), so the run can be re-evaluated
                           after the sandbox container is gone
    evaluation/            the evaluation report (written by agent_evaluation, never read here)

Where the reports come from, first match wins: the `reports_dir` argument, <run folder>/seo_reports, the manifest's
reports_dir (when that folder still exists).

Loading never raises for a damaged log: a line that is not valid JSON is counted in `malformed_log_lines` (the
log-integrity evaluator reports it) and the rest of the log is still used.
"""

import json
from pathlib import Path

from seo_agents.agent_evaluation.agent_run_record.agent_run_record import AgentRunRecord
from seo_agents.shared.observability.agent_run_event import AgentRunEvent
from seo_agents.shared.observability.agent_run_log_sinks import RUN_LOG_FILE_NAME

RUN_MANIFEST_FILE_NAME = 'run_manifest.json'
KEPT_REPORTS_FOLDER_NAME = 'seo_reports'


class AgentRunRecordLoader:
    """`AgentRunRecordLoader().load(run_dir)` -> AgentRunRecord."""

    def load(self, run_dir_or_log_path, *, reports_dir=None, pipeline_state=None):
        """run_dir_or_log_path: the run folder, or the agent_run_log.jsonl file itself.
        reports_dir / pipeline_state: given by the pipeline's evaluation step; otherwise taken from the run folder."""
        path = Path(run_dir_or_log_path)
        run_dir = path.parent if path.is_file() else path
        log_path = path if path.is_file() else path / RUN_LOG_FILE_NAME
        events, malformed = self.read_events(log_path)
        manifest = self.read_manifest(run_dir)
        return AgentRunRecord(events, run_id=manifest.get('run_id'), run_dir=run_dir,
                              reports_dir=self.resolve_reports_dir(run_dir, reports_dir, manifest),
                              pipeline_state=pipeline_state if pipeline_state is not None else manifest.get('pipeline_state'),
                              malformed_log_lines=malformed)

    def read_events(self, log_path):
        """(events, number of malformed lines). A missing log gives ([], 0)."""
        events, malformed = [], 0
        if not log_path.is_file():
            return events, malformed
        with log_path.open(encoding='utf-8', errors='replace') as stream:
            for line in stream:
                line = line.strip()
                if not line:
                    continue
                try:
                    data = json.loads(line)
                except ValueError:
                    malformed += 1
                    continue
                if not isinstance(data, dict):
                    malformed += 1
                    continue
                events.append(AgentRunEvent.from_json_dict(data))
        return events, malformed

    def read_manifest(self, run_dir):
        """The parsed run_manifest.json, or {} when it is missing or unreadable."""
        path = run_dir / RUN_MANIFEST_FILE_NAME
        if not path.is_file():
            return {}
        try:
            manifest = json.loads(path.read_text(encoding='utf-8'))
        except (OSError, ValueError):
            return {}
        return manifest if isinstance(manifest, dict) else {}

    def resolve_reports_dir(self, run_dir, reports_dir, manifest):
        candidates = [reports_dir, run_dir / KEPT_REPORTS_FOLDER_NAME, manifest.get('reports_dir')]
        for candidate in candidates:
            if candidate and Path(candidate).is_dir():
                return Path(candidate)
        return None

    def write_manifest(self, run_dir, run_id, reports_dir, pipeline_state):
        """Save what a later `python -m seo_agents.agent_evaluation <run_dir>` needs to evaluate this run again."""
        run_dir = Path(run_dir)
        run_dir.mkdir(parents=True, exist_ok=True)
        manifest = {'run_id': run_id, 'reports_dir': str(reports_dir) if reports_dir else None,
                    'pipeline_state': pipeline_state or {}}
        path = run_dir / RUN_MANIFEST_FILE_NAME
        path.write_text(json.dumps(manifest, indent=2, default=str), encoding='utf-8')
        return path
