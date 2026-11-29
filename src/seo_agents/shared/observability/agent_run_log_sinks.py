"""Where run-log events go. AgentRunLogger hands every event to each of its sinks (Strategy pattern: one small class
per destination, all with the same two methods).

    AgentRunLogSink      the interface: write(event), close()
    JsonlFileLogSink     one JSON object per line in <run_dir>/agent_run_log.jsonl (what the evaluators read)
    ConsoleLogSink       a short terminal line for the events the step logger does not already print
                         (workflow nodes, tool calls, model calls, evaluations)
    InMemoryLogSink      keeps the events in a list (tests, and evaluating a run without touching the disk)

The Langfuse sink lives with the other external services:
external_service_clients/langfuse_tracing/langfuse_trace_sink.py.
"""

import json
import threading
from pathlib import Path

from seo_agents.shared.observability.agent_run_event import (EVENT_FINISHED, EVENT_POINT, EVENT_STARTED, STATUS_ERROR,
                                                             PointKind, SpanKind)
from seo_agents.shared.workflow_support.step_logger import write_line

RUN_LOG_FILE_NAME = 'agent_run_log.jsonl'


class AgentRunLogSink:
    """One destination of the run log."""

    def write(self, event):
        """Record one AgentRunEvent."""
        raise NotImplementedError

    def close(self):
        """Flush and release whatever the sink holds (nothing by default)."""


class JsonlFileLogSink(AgentRunLogSink):
    """Appends one JSON line per event. Every line is flushed at once, so the log is complete up to the last event
    even when the process is killed."""

    def __init__(self, path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.stream = self.path.open('a', encoding='utf-8')
        self.lock = threading.Lock()

    def write(self, event):
        line = json.dumps(event.to_json_dict(), ensure_ascii=False, default=str)
        with self.lock:
            if self.stream.closed:
                return
            self.stream.write(line + '\n')
            self.stream.flush()

    def close(self):
        with self.lock:
            if not self.stream.closed:
                self.stream.close()


class InMemoryLogSink(AgentRunLogSink):
    """Keeps every event in `self.events`."""

    def __init__(self):
        self.events = []
        self.lock = threading.Lock()

    def write(self, event):
        with self.lock:
            self.events.append(event)


class ConsoleLogSink(AgentRunLogSink):
    """Prints the events a person watching the run wants to see and the step logger does not print already.

    Run, pipeline-step and operation spans and plain messages are printed by step_logger itself (START / DONE lines),
    so they are skipped here. Lines this sink adds:

        NODE  > keyword_research.load
        NODE  < keyword_research.load ok (1.2s)
        TOOL  > content_writer.write
        TOOL  < content_writer.write error (0.4s): ValueError: ...
        MODEL > onpage:page-plan (anthropic/claude-sonnet-5.5)
        MODEL < onpage:page-plan error (3.0s): ...          (a successful call is already printed as 'model call: {...}')
        EVAL  < pipeline_step_completion passed score=1.0
    """

    LABELS = {SpanKind.WORKFLOW_NODE: 'NODE ', SpanKind.TOOL_CALL: 'TOOL ', SpanKind.MODEL_CALL: 'MODEL',
              SpanKind.EVALUATION: 'EVAL '}
    PRINTED_POINTS = (PointKind.TOOL_CALLS_SUPPRESSED, PointKind.PROVIDER_ERROR)

    def __init__(self, print_line=write_line):
        self.print_line = print_line

    def write(self, event):
        line = self.line_for(event)
        if line:
            self.print_line(line)

    def line_for(self, event):
        """The terminal line for `event`, or None when the event is not printed."""
        if event.event_type == EVENT_POINT:
            return self.point_line(event)
        label = self.LABELS.get(event.kind)
        if label is None:
            return None
        if event.event_type == EVENT_STARTED:
            return self.started_line(label, event)
        if event.event_type == EVENT_FINISHED:
            return self.finished_line(label, event)
        return None

    def started_line(self, label, event):
        if event.kind == SpanKind.EVALUATION:
            return None  # one line per evaluation, printed when it finishes
        model = event.attributes.get('model')
        return label + ' > ' + event.name + (' (' + str(model) + ')' if model else '')

    def finished_line(self, label, event):
        if event.kind == SpanKind.MODEL_CALL and event.status != STATUS_ERROR:
            return None  # token_usage_tracking.record_usage already printed 'model call: {...}'
        line = label + ' < ' + event.name + ' ' + str(event.status or '')
        if event.kind == SpanKind.EVALUATION:
            outcome = event.attributes.get('outcome')
            score = event.attributes.get('score')
            return label + ' < ' + event.name + ' ' + str(outcome) + ('' if score is None else ' score=' + str(score))
        if event.duration_seconds is not None:
            line += ' (' + str(round(event.duration_seconds, 2)) + 's)'
        if event.error:
            line += ': ' + str(event.error)[:200]
        return line

    def point_line(self, event):
        if event.kind not in self.PRINTED_POINTS:
            return None  # messages and rejected answers were printed by step_logger.log() at the call site
        return 'NOTE  ' + event.kind + ' ' + event.name + (': ' + event.message if event.message else '')
