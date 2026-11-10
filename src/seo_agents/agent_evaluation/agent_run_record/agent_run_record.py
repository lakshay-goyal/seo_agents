"""AgentRunRecord: one finished (or crashed) run, as the evaluators see it.

An evaluator never opens a file or parses a log line. It receives ONE AgentRunRecord and asks it questions:

    what happened (from agent_run_log.jsonl, see shared/observability/agent_run_event.py)
        run.pipeline_steps()                 the pipeline step spans, in the order they started
        run.pipeline_step('keywords')        one step span (None when it never started)
        run.workflow_nodes(stage='onpage')   LangGraph node spans
        run.tool_calls(stage='keywords')     tool call spans
        run.model_calls()                    model call spans (tokens, cost, prompt, completion)
        run.spans(kind=..., stage=..., name=...)   any spans
        run.point_events(kind=...)           point events (messages, rejected answers, provider errors)
        run.unfinished_spans()               spans that started and never finished (crash, hang)
        run.children_of(span) / run.parent_of(span)

    what it produced (the JSON reports under seo_reports/)
        run.reports_dir                      Path, or None when the reports are not available
        run.report_exists('keywords/keyword_map.json')
        run.read_report_json('keywords/keyword_map.json')   parsed JSON, or None (missing / unreadable; the reason
                                                            is kept in run.report_read_errors)
        run.report_files('onpage/**/*.json')

    how the pipeline ended
        run.pipeline_state                   dict of SeoPipelineState fields ({} when unknown): errors, keywords_dir ...
        run.pipeline_errors                  the 'step: Error: message' strings of failed optional steps

AgentRunSpan is a `started` + `finished` event pair joined on span_id. A span without a finished event has
status SPAN_UNFINISHED and no duration.
"""

from dataclasses import dataclass, field
from datetime import datetime
import json
from pathlib import Path

from seo_agents.shared.observability.agent_run_event import (EVENT_FINISHED, EVENT_POINT, EVENT_STARTED, STATUS_ERROR,
                                                             STATUS_OK, SpanKind)

SPAN_UNFINISHED = 'unfinished'


@dataclass
class AgentRunSpan:
    """One span of the run: something that started and (normally) finished."""

    span_id: str
    kind: str
    name: str
    parent_span_id: str | None = None
    stage: str | None = None
    started_at: str = ''
    finished_at: str | None = None
    duration_seconds: float | None = None
    status: str = SPAN_UNFINISHED        # 'ok' | 'error' | 'skipped' | 'unfinished'
    input: object = None
    output: object = None
    error: str | None = None
    attributes: dict = field(default_factory=dict)
    start_sequence: int = 0              # position of the started event in the log (stable ordering)

    @property
    def succeeded(self):
        return self.status == STATUS_OK

    @property
    def failed(self):
        return self.status == STATUS_ERROR

    @property
    def finished(self):
        return self.status != SPAN_UNFINISHED

    def attribute(self, name, default=None):
        return self.attributes.get(name, default)


def parse_timestamp(text):
    """datetime for an event timestamp, or None when it is missing or malformed."""
    try:
        return datetime.fromisoformat(text)
    except (TypeError, ValueError):
        return None


class AgentRunRecord:
    """Everything known about one run. Built by AgentRunRecordLoader (from files) or directly from events (tests)."""

    def __init__(self, events, *, run_id=None, reports_dir=None, run_dir=None, pipeline_state=None,
                 malformed_log_lines=0):
        self.events = list(events)
        self.run_id = run_id or next((event.run_id for event in self.events if event.run_id), 'unknown-run')
        self.reports_dir = Path(reports_dir) if reports_dir else None
        self.run_dir = Path(run_dir) if run_dir else None
        self.pipeline_state = dict(pipeline_state or {})
        self.malformed_log_lines = malformed_log_lines   # log lines that were not valid JSON (a truncated write)
        self.report_read_errors = {}                     # relative path -> why read_report_json() returned None
        self.all_spans = self.build_spans(self.events)
        self.spans_by_id = {span.span_id: span for span in self.all_spans}

    # ------------------------------------------------------------------ building spans from events
    @staticmethod
    def build_spans(events):
        """Join started / finished events on span_id; spans are returned in the order they started.
        A finished event without a started one (a log that begins mid-run) still produces a span."""
        spans = {}
        for position, event in enumerate(events):
            if event.event_type == EVENT_POINT or not event.span_id:
                continue
            span = spans.get(event.span_id)
            if span is None:
                span = AgentRunSpan(span_id=event.span_id, kind=event.kind, name=event.name,
                                    parent_span_id=event.parent_span_id, stage=event.stage,
                                    started_at=event.timestamp, start_sequence=position)
                spans[event.span_id] = span
            if event.event_type == EVENT_STARTED:
                span.input = event.input
                span.attributes.update(event.attributes)
            elif event.event_type == EVENT_FINISHED:
                span.finished_at = event.timestamp
                span.duration_seconds = event.duration_seconds
                span.status = event.status or STATUS_OK
                span.output = event.output
                span.error = event.error
                span.attributes.update(event.attributes)
        return sorted(spans.values(), key=lambda span: span.start_sequence)

    # ------------------------------------------------------------------ what happened
    def spans(self, kind=None, stage=None, name=None):
        """Spans filtered by kind / stage / exact name (None = any), in start order."""
        return [span for span in self.all_spans
                if (kind is None or span.kind == kind) and (stage is None or span.stage == stage)
                and (name is None or span.name == name)]

    def pipeline_steps(self):
        return self.spans(kind=SpanKind.PIPELINE_STEP)

    def pipeline_step(self, name):
        """The span of one pipeline step (the last one when it ran twice), or None when it never started."""
        steps = self.spans(kind=SpanKind.PIPELINE_STEP, name=name)
        return steps[-1] if steps else None

    def workflow_nodes(self, stage=None):
        return self.spans(kind=SpanKind.WORKFLOW_NODE, stage=stage)

    def tool_calls(self, stage=None):
        return self.spans(kind=SpanKind.TOOL_CALL, stage=stage)

    def model_calls(self, stage=None):
        return self.spans(kind=SpanKind.MODEL_CALL, stage=stage)

    def run_spans(self):
        return self.spans(kind=SpanKind.RUN)

    def point_events(self, kind=None, stage=None):
        return [event for event in self.events if event.event_type == EVENT_POINT
                and (kind is None or event.kind == kind) and (stage is None or event.stage == stage)]

    def unfinished_spans(self, exclude_kinds=(SpanKind.RUN, SpanKind.EVALUATION)):
        """Spans that never finished. The run span and the evaluation spans are still open while the evaluators
        run inside the pipeline, so they are left out by default."""
        return [span for span in self.all_spans if not span.finished and span.kind not in exclude_kinds
                and not (span.kind == SpanKind.PIPELINE_STEP and span.name == 'evaluate')]

    def children_of(self, span):
        return [child for child in self.all_spans if child.parent_span_id == span.span_id]

    def parent_of(self, span):
        return self.spans_by_id.get(span.parent_span_id)

    def enclosing_span(self, span, kind):
        """The nearest ancestor of `span` with the given kind (e.g. the workflow node a tool call ran in), or None."""
        seen = set()
        parent = self.parent_of(span)
        while parent is not None and parent.span_id not in seen:
            if parent.kind == kind:
                return parent
            seen.add(parent.span_id)
            parent = self.parent_of(parent)
        return None

    def wall_clock_seconds(self):
        """Seconds between the first and the last event (None when the timestamps are unusable)."""
        times = [moment for moment in (parse_timestamp(event.timestamp) for event in self.events) if moment]
        if len(times) < 2:
            return None
        return round((max(times) - min(times)).total_seconds(), 3)

    def model_usage(self):
        """Totals over every model call: calls, tokens, cost (None when no call reported a cost) and a per-model table."""
        totals = {'calls': 0, 'failed_calls': 0, 'input_tokens': 0, 'output_tokens': 0, 'cached_input_tokens': 0,
                  'cost_usd': None, 'by_model': {}}
        for call in self.model_calls():
            row = totals['by_model'].setdefault(str(call.attribute('model') or 'unknown'),
                                                {'calls': 0, 'input_tokens': 0, 'output_tokens': 0, 'cost_usd': None})
            for table in (totals, row):
                table['calls'] += 1
                table['input_tokens'] += int(call.attribute('input_tokens') or 0)
                table['output_tokens'] += int(call.attribute('output_tokens') or 0)
                cost = call.attribute('cost_usd')
                if isinstance(cost, (int, float)):
                    table['cost_usd'] = round((table['cost_usd'] or 0.0) + cost, 6)
            totals['cached_input_tokens'] += int(call.attribute('cached_input_tokens') or 0)
            totals['failed_calls'] += 1 if call.failed else 0
        return totals

    # ------------------------------------------------------------------ how the pipeline ended
    @property
    def pipeline_errors(self):
        errors = self.pipeline_state.get('errors') or []
        return [str(error) for error in errors] if isinstance(errors, list) else [str(errors)]

    # ------------------------------------------------------------------ what it produced
    def report_path(self, relative_path):
        """Path of a report under reports_dir, or None when there is no reports_dir."""
        return self.reports_dir / relative_path if self.reports_dir else None

    def report_exists(self, relative_path):
        path = self.report_path(relative_path)
        return bool(path and path.is_file())

    def read_report_json(self, relative_path, default=None):
        """The parsed JSON report, or `default` when it is missing, unreadable or not valid JSON
        (the reason is recorded in report_read_errors[relative_path])."""
        path = self.report_path(relative_path)
        if path is None:
            self.report_read_errors[relative_path] = 'no reports directory'
            return default
        if not path.is_file():
            self.report_read_errors[relative_path] = 'file not found'
            return default
        try:
            return json.loads(path.read_text(encoding='utf-8'))
        except (OSError, ValueError, RecursionError) as error:   # RecursionError: absurdly deep nesting
            self.report_read_errors[relative_path] = type(error).__name__
            return default

    def report_files(self, pattern='**/*.json'):
        """Report files matching a glob pattern, as sorted paths relative to reports_dir ('' when none)."""
        if not self.reports_dir or not self.reports_dir.is_dir():
            return []
        return sorted(str(path.relative_to(self.reports_dir)) for path in self.reports_dir.glob(pattern) if path.is_file())
