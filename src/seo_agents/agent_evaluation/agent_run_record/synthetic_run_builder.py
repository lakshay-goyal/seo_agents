"""SyntheticRunBuilder: write a run log by hand, to try an evaluator on a situation without running the agent.

Evaluations need their own tests: "does the step-completion evaluator really fail when a step never finished?".
Producing that situation with the real agent is slow and unreliable; describing it with this builder takes a few lines:

    builder = SyntheticRunBuilder()
    with builder.open_span(SpanKind.RUN, 'seo-pipeline', attributes={'phase': 'analyze'}):
        with builder.pipeline_step('clone'):
            pass
        with builder.pipeline_step('keywords'):
            builder.tool_call('keyword_data_aggregator', 'expand', status=STATUS_ERROR, error='TimeoutError: slow')
            builder.model_call('keyword_research:keyword-ideation', input_tokens=900, output_tokens=200, cost_usd=0.004)
        builder.start_span(SpanKind.PIPELINE_STEP, 'onpage')        # started, never finished: a crash
    run = builder.build(reports_dir=some_folder, pipeline_state={'errors': []})

    SyntheticRunBuilder.healthy_pipeline_run()    # a complete, problem-free run to start from

The builder emits real AgentRunEvent objects (the same class the logger writes), with a fake clock: every event is
`seconds_between_events` after the previous one and a span's duration is whatever you pass.
"""

from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path

from seo_agents.agent_evaluation.agent_run_record.agent_run_record import AgentRunRecord
from seo_agents.shared.observability.agent_run_event import (EVENT_FINISHED, EVENT_POINT, EVENT_STARTED,
                                                             OPTIONAL_PIPELINE_STEPS, STATUS_OK, AgentRunEvent, PointKind,
                                                             SpanKind)
from seo_agents.shared.observability.agent_run_log_sinks import RUN_LOG_FILE_NAME

PIPELINE_STEP_LABELS = {'clone': '1/8 clone', 'install': '2/8 install dependencies', 'explore': '3/8 explore repository',
                        'keywords': '4/8 keyword research', 'onpage': '5/8 on-page + technical SEO',
                        'offpage': '6/8 off-page SEO', 'bundle': '7/8 write bundle', 'evaluate': '8/8 evaluate run'}


class SyntheticRunBuilder:
    """Collects hand-written events; build() turns them into an AgentRunRecord."""

    def __init__(self, run_id='synthetic-run', started_at=None, seconds_between_events=0.01):
        self.run_id = run_id
        self.clock = started_at or datetime(2026, 1, 1, 9, 0, 0, tzinfo=timezone.utc)
        self.seconds_between_events = seconds_between_events
        self.events = []
        self.open_span_ids = []      # the spans we are inside, outermost first
        self.current_stage = None
        self.span_counter = 0

    # ------------------------------------------------------------------ low level: one event at a time
    def emit(self, event_type, kind, name, **values):
        self.clock += timedelta(seconds=self.seconds_between_events)
        event = AgentRunEvent(run_id=self.run_id, sequence=len(self.events) + 1,
                              timestamp=self.clock.isoformat(timespec='milliseconds'), event_type=event_type, kind=kind,
                              name=name, stage=values.pop('stage', self.current_stage), **values)
        self.events.append(event)
        return event

    def start_span(self, kind, name, *, attributes=None, input=None, parent_span_id=None):
        """A started event with no finished event (yet): returns the span id for finish_span()."""
        self.span_counter += 1
        span_id = 'span-' + str(self.span_counter)
        if kind == SpanKind.PIPELINE_STEP:
            self.current_stage = name
        parent = parent_span_id or (self.open_span_ids[-1] if self.open_span_ids else None)
        self.emit(EVENT_STARTED, kind, name, span_id=span_id, parent_span_id=parent, input=input,
                  attributes=dict(attributes or {}))
        return span_id

    def finish_span(self, span_id, kind, name, *, status=STATUS_OK, duration_seconds=1.0, output=None, error=None,
                    attributes=None, parent_span_id=None):
        self.clock += timedelta(seconds=duration_seconds)
        self.emit(EVENT_FINISHED, kind, name, span_id=span_id, parent_span_id=parent_span_id, status=status,
                  duration_seconds=duration_seconds, output=output, error=error, attributes=dict(attributes or {}))
        if kind == SpanKind.PIPELINE_STEP:
            self.current_stage = None

    @contextmanager
    def open_span(self, kind, name, *, status=STATUS_OK, duration_seconds=1.0, attributes=None, input=None, output=None,
                  error=None):
        """A span that contains whatever is built inside the `with` block."""
        parent = self.open_span_ids[-1] if self.open_span_ids else None
        span_id = self.start_span(kind, name, attributes=attributes, input=input)
        self.open_span_ids.append(span_id)
        try:
            yield span_id
        finally:
            self.open_span_ids.pop()
            self.finish_span(span_id, kind, name, status=status, duration_seconds=duration_seconds, output=output,
                             error=error, parent_span_id=parent)

    def span(self, kind, name, **values):
        """A span with nothing inside it (started and finished at once); returns its span id."""
        with self.open_span(kind, name, **values) as span_id:
            return span_id

    def point(self, kind, name, *, message=None, attributes=None):
        parent = self.open_span_ids[-1] if self.open_span_ids else None
        return self.emit(EVENT_POINT, kind, name, parent_span_id=parent, message=message, attributes=dict(attributes or {}))

    # ------------------------------------------------------------------ the usual things a run contains
    def pipeline_step(self, name, *, status=STATUS_OK, duration_seconds=1.0, error=None):
        """`with builder.pipeline_step('keywords'):` a pipeline step span (label and optional flag filled in)."""
        attributes = {'label': PIPELINE_STEP_LABELS.get(name, name), 'optional': name in OPTIONAL_PIPELINE_STEPS}
        return self.open_span(SpanKind.PIPELINE_STEP, name, status=status, duration_seconds=duration_seconds,
                              attributes=attributes, error=error)

    def workflow_node(self, workflow, node, *, agent_key=None, status=STATUS_OK, duration_seconds=0.5, error=None):
        """`with builder.workflow_node('keyword_research', 'load'):` a LangGraph node span."""
        attributes = {'workflow': workflow, 'node': node, 'agent_key': agent_key or workflow + '.' + node}
        return self.open_span(SpanKind.WORKFLOW_NODE, workflow + '.' + node, status=status,
                              duration_seconds=duration_seconds, attributes=attributes, error=error)

    def tool_call(self, tool, method, *, agent_key=None, status=STATUS_OK, duration_seconds=0.1, input=None, output=None,
                  error=None):
        attributes = {'tool': tool, 'method': method}
        if agent_key:
            attributes['agent_key'] = agent_key
        return self.span(SpanKind.TOOL_CALL, tool + '.' + method, status=status, duration_seconds=duration_seconds,
                         attributes=attributes, input=input, output=output, error=error)

    def model_call(self, label, *, model='test/model', tier='small', status=STATUS_OK, duration_seconds=2.0,
                   input_tokens=500, output_tokens=100, cached_input_tokens=0, cost_usd=0.001, finish_reason='stop',
                   prompt=None, completion='{"ok": true}', error=None):
        attributes = {'model': model, 'tier': tier, 'label': label, 'input_tokens': input_tokens,
                      'output_tokens': output_tokens, 'cached_input_tokens': cached_input_tokens, 'cost_usd': cost_usd,
                      'finish_reason': finish_reason}
        messages = prompt if prompt is not None else [{'role': 'system', 'content': 'You are a test prompt.'},
                                                      {'role': 'user', 'content': '{"page": "/"}'}]
        return self.span(SpanKind.MODEL_CALL, label, status=status, duration_seconds=duration_seconds,
                         attributes=attributes, input=messages, output=completion, error=error)

    def message(self, text):
        return self.point(PointKind.MESSAGE, 'log', message=text)

    def validation_rejected(self, writer, skill, *, attempt=1, tier='small', feedback='ValueError: invalid answer'):
        return self.point(PointKind.VALIDATION_REJECTED, writer + ':' + skill, message=feedback,
                          attributes={'writer': writer, 'skill': skill, 'attempt': attempt, 'tier': tier,
                                      'feedback': feedback})

    # ------------------------------------------------------------------ results
    def build(self, *, reports_dir=None, pipeline_state=None, run_dir=None, malformed_log_lines=0):
        return AgentRunRecord(self.events, run_id=self.run_id, reports_dir=reports_dir, run_dir=run_dir,
                              pipeline_state=pipeline_state, malformed_log_lines=malformed_log_lines)

    def write_log(self, run_dir):
        """Write the events as <run_dir>/agent_run_log.jsonl (to test the loader and the command line); returns the path."""
        run_dir = Path(run_dir)
        run_dir.mkdir(parents=True, exist_ok=True)
        path = run_dir / RUN_LOG_FILE_NAME
        with path.open('w', encoding='utf-8') as stream:
            for event in self.events:
                stream.write(json.dumps(event.to_json_dict(), ensure_ascii=False) + '\n')
        return path

    # ------------------------------------------------------------------ a ready-made healthy run
    @classmethod
    def healthy_pipeline_builder(cls, run_id='healthy-run'):
        """A builder already holding a complete, problem-free pipeline run (steps 1-7, a few nodes, tools and model
        calls in each stage). Add more events to it, or call build()."""
        builder = cls(run_id=run_id)
        with builder.open_span(SpanKind.RUN, 'seo-pipeline', duration_seconds=0.0,
                               attributes={'phase': 'analyze', 'github_url': 'https://github.com/example/site'}):
            with builder.pipeline_step('clone'):
                builder.message('analysed commit: ' + 'a' * 40)
            with builder.pipeline_step('install'):
                builder.message('skipped: building is off (pass --build to install and build the repository)')
            with builder.pipeline_step('explore'):
                with builder.workflow_node('codebase_exploration', 'capture_snapshot',
                                           agent_key='codebase_exploration.repository_snapshot'):
                    builder.tool_call('repository_snapshot', 'capture', agent_key='codebase_exploration.repository_snapshot')
                with builder.workflow_node('codebase_exploration', 'routes', agent_key='routes'):
                    builder.tool_call('route_discovery', 'discover', agent_key='routes')
                with builder.workflow_node('site_model', 'gap_worker', agent_key='site_model.gap_worker'):
                    builder.model_call('gap:topic-intent')
            with builder.pipeline_step('keywords'):
                with builder.workflow_node('keyword_research', 'load'):
                    builder.tool_call('page_brief_selector', 'select', agent_key='keyword_research.load')
                with builder.workflow_node('keyword_research', 'research_loop'):
                    builder.model_call('keyword_research:keyword-ideation', tier='mid')
                    builder.tool_call('keyword_data_aggregator', 'enrich', agent_key='keyword_research.research_loop')
                    builder.tool_call('jev_keyword_judge', 'judge', agent_key='keyword_research.research_loop')
                with builder.workflow_node('keyword_research', 'write'):
                    builder.tool_call('keyword_report_writer', 'write', agent_key='keyword_research.write')
            with builder.pipeline_step('onpage'):
                with builder.workflow_node('onpage', 'load'):
                    builder.tool_call('exploration_reports', 'load', agent_key='onpage.load')
                with builder.workflow_node('onpage', 'page_plan'):
                    builder.tool_call('content_writer', 'write', agent_key='onpage.page_plan')
                    builder.model_call('onpage:page-plan', tier='mid')
                with builder.workflow_node('onpage', 'write'):
                    builder.tool_call('onpage_report_writer', 'write', agent_key='onpage.write')
            with builder.pipeline_step('offpage'):
                with builder.workflow_node('offpage', 'discover'):
                    builder.tool_call('public_web_page_client', 'fetch', agent_key='offpage.discover')
                with builder.workflow_node('offpage', 'write'):
                    builder.tool_call('off_page_report_writer', 'write', agent_key='offpage.write')
            with builder.pipeline_step('bundle'):
                builder.message('bundle written')
        return builder

    @classmethod
    def healthy_pipeline_run(cls, *, reports_dir=None, pipeline_state=None):
        """The AgentRunRecord of healthy_pipeline_builder()."""
        state = {'errors': []} if pipeline_state is None else pipeline_state
        return cls.healthy_pipeline_builder().build(reports_dir=reports_dir, pipeline_state=state)
