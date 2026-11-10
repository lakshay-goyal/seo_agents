"""LangfuseTraceSink: copy the agent run log to Langfuse as ONE trace per run.

AgentRunLogger hands every AgentRunEvent to its sinks; this sink turns each event into a call on the Langfuse SDK:

    event                        Langfuse
    ---------------------------  -----------------------------------------------------------------------------
    started   (a span begins)    a new observation, created from its PARENT observation so the tree in Langfuse
                                 is the tree of the run log (OBSERVATION_TYPES says which kind: run -> agent,
                                 pipeline step / workflow node -> chain, tool call -> tool,
                                 model call -> generation, evaluation -> evaluator, operation -> span)
    finished  (the span ends)    update(output, metadata, level ERROR + the error text when it failed;
                                 a model call also gets its token usage and cost) and end()
    point     (one instant)      an event observation on the parent (level WARNING for a rejected answer, a
                                 provider error and a failed optional step)

Three facts about the SDK (langfuse 5.x, OpenTelemetry based) shape this file:

1. Parents are explicit. Events arrive from many threads, so the sink never asks the SDK for "the current span".
   It keeps `observations` (run-log span id -> Langfuse observation) and creates every child from its parent
   object. A span whose parent this sink never saw (it started before the sink existed) is attached to the trace
   itself with trace_context={'trace_id': ...}.
2. The trace id is derived from the run id: Langfuse.create_trace_id(seed=run_id). Another process that knows the run
   id (LangfuseScorePublisher) therefore finds the same trace.
3. The trace name, session id and tags are NOT stored on a trace object: the SDK copies them onto each observation
   when it is created, from a context that belongs to the calling thread. So every creation here runs inside
   trace_scope() (the SDK's propagate_attributes), whatever thread it happens on.

Tracing must never stop the agent: every SDK error is caught, the first one is printed, later ones are silent.
The SDK itself sends the data from a background thread; close() ends what is still open and flushes.
"""

import threading

from seo_agents.shared.errors.error_reporting import describe_error
from seo_agents.shared.observability.agent_run_event import (EVENT_FINISHED, EVENT_POINT, EVENT_STARTED, STATUS_ERROR,
                                                             STATUS_SKIPPED, PointKind, SpanKind)
from seo_agents.shared.observability.agent_run_log_sinks import AgentRunLogSink
from seo_agents.shared.workflow_support.step_logger import write_line

# AgentRunEvent.kind of a span -> the Langfuse observation type (`as_type`) it is shown as.
OBSERVATION_TYPES = {
    SpanKind.RUN: 'agent',
    SpanKind.PIPELINE_STEP: 'chain',
    SpanKind.WORKFLOW_NODE: 'chain',
    SpanKind.TOOL_CALL: 'tool',
    SpanKind.MODEL_CALL: 'generation',
    SpanKind.EVALUATION: 'evaluator',
    SpanKind.OPERATION: 'span',
}
DEFAULT_OBSERVATION_TYPE = 'span'

# Point events that deserve attention in the Langfuse UI; every other point keeps the default level.
POINT_LEVELS = {
    PointKind.VALIDATION_REJECTED: 'WARNING',
    PointKind.PROVIDER_ERROR: 'WARNING',
    PointKind.STEP_ERROR: 'WARNING',
}

TRACE_TAG = 'seo-agents'
TRACE_ATTRIBUTE_CHARS = 200     # the SDK drops a trace name, session id or tag longer than this
ERROR_TEXT_LIMIT = 200


def sdk_propagate_attributes():
    """The SDK's `propagate_attributes` context manager (imported here so this module loads without the SDK)."""
    from langfuse import propagate_attributes
    return propagate_attributes


def whole_number(value):
    """int(value) when it is a number, else None (bool is not a token count)."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return int(value)


def generation_usage_details(attributes):
    """Token counts of one model call under the keys Langfuse sums up, or {} when the call reported none.

    The run log's `input_tokens` INCLUDES the tokens read from the prompt cache. Langfuse adds up the keys of
    usage_details, so the cached part is moved to its own key ('input_cache_read', the name Langfuse's LangChain
    integration uses) and 'input' keeps only the uncached tokens."""
    input_tokens = whole_number(attributes.get('input_tokens'))
    output_tokens = whole_number(attributes.get('output_tokens'))
    cached_tokens = whole_number(attributes.get('cached_input_tokens')) or 0
    if input_tokens is None and output_tokens is None:
        return {}
    usage = {'input': max(0, (input_tokens or 0) - cached_tokens), 'output': output_tokens or 0,
             'total': (input_tokens or 0) + (output_tokens or 0)}
    if cached_tokens:
        usage['input_cache_read'] = cached_tokens
    return usage


def generation_cost_details(attributes):
    """{'total': <US dollars>} for a model call whose cost is known, else {} (Langfuse then estimates it itself)."""
    cost = attributes.get('cost_usd')
    if isinstance(cost, bool) or not isinstance(cost, (int, float)):
        return {}
    return {'total': float(cost)}


class LangfuseTraceSink(AgentRunLogSink):
    """Mirrors the events of one run as one Langfuse trace. Thread-safe; never raises."""

    def __init__(self, client, run_id, run_name, attributes=None, *, propagate_attributes=None, print_line=write_line):
        self.client = client
        self.run_id = str(run_id)
        self.run_name = str(run_name)[:TRACE_ATTRIBUTE_CHARS]
        self.tags = self.trace_tags(attributes or {})
        self.trace_id = client.create_trace_id(seed=self.run_id)
        self.propagate_attributes = propagate_attributes or sdk_propagate_attributes()
        self.print_line = print_line
        self.lock = threading.Lock()
        self.observations = {}      # run-log span id -> the open Langfuse observation mirroring it
        self.closed = False
        self.warned = False

    @staticmethod
    def trace_tags(attributes):
        """['seo-agents', '<phase>']: how runs are filtered in the Langfuse UI. The phase is read from the attributes
        given to the constructor and again from the 'run' span when it starts (the first event of a run)."""
        phase = attributes.get('phase')
        return [TRACE_TAG] + ([str(phase)[:TRACE_ATTRIBUTE_CHARS]] if phase else [])

    # ------------------------------------------------------------------ the AgentRunLogSink interface
    def write(self, event):
        if self.closed:
            return
        try:
            if event.event_type == EVENT_STARTED:
                self.write_started(event)
            elif event.event_type == EVENT_FINISHED:
                self.write_finished(event)
            elif event.event_type == EVENT_POINT:
                self.write_point(event)
        except Exception as error:  # noqa: BLE001 - tracing is best effort; the agent keeps running
            self.warn_once(error)

    def close(self):
        """End every observation that never finished (marked 'unfinished'), then send what is still buffered."""
        with self.lock:
            if self.closed:
                return
            self.closed = True
            unfinished = list(self.observations.values())
            self.observations.clear()
        for observation in reversed(unfinished):    # children were added after their parents: end them first
            self.safely(self.end_unfinished, observation)
        self.safely(self.client.flush)

    # ------------------------------------------------------------------ one method per event type
    def write_started(self, event):
        """A span began: create its observation under the parent's observation (or directly under the trace)."""
        if event.kind == SpanKind.RUN:
            self.tags = self.trace_tags(event.attributes) if event.attributes.get('phase') else self.tags
        arguments = {'name': event.name, 'as_type': OBSERVATION_TYPES.get(event.kind, DEFAULT_OBSERVATION_TYPE),
                     'input': event.input, 'metadata': self.metadata_of(event)}
        if event.kind == SpanKind.MODEL_CALL:
            arguments['model'] = event.attributes.get('model')
        parent = self.open_observation(event.parent_span_id)
        with self.trace_scope():
            if parent is None:
                observation = self.client.start_observation(trace_context={'trace_id': self.trace_id}, **arguments)
            else:
                observation = parent.start_observation(**arguments)
        with self.lock:
            self.observations[event.span_id] = observation

    def write_finished(self, event):
        """The span ended: record what came out and how it went, then end the observation."""
        with self.lock:
            observation = self.observations.pop(event.span_id, None)
        if observation is None:
            return  # its started event was never mirrored (it began before this sink existed, or creating it failed)
        try:
            observation.update(**self.finished_update(event))
        finally:
            observation.end()

    def write_point(self, event):
        """Something happened at one instant: an event observation on the span it happened in."""
        is_plain_log_line = event.kind == PointKind.MESSAGE
        arguments = {'name': event.name, 'level': POINT_LEVELS.get(event.kind),
                     'status_message': event.message or event.attributes.get('error'),
                     # a run logs many plain lines; they carry nothing but their text, so no metadata is built
                     'metadata': None if is_plain_log_line else self.metadata_of(event)}
        parent = self.open_observation(event.parent_span_id)
        with self.trace_scope():
            if parent is None:
                self.client.create_event(trace_context={'trace_id': self.trace_id}, **arguments)
            else:
                parent.create_event(**arguments)

    # ------------------------------------------------------------------ what is sent
    def finished_update(self, event):
        """The keyword arguments of observation.update() for a finished event."""
        update = {'output': event.output, 'metadata': self.metadata_of(event)}
        if event.status == STATUS_ERROR:
            update['level'] = 'ERROR'
            update['status_message'] = event.error or 'error'
        elif event.status == STATUS_SKIPPED:
            update['status_message'] = 'skipped: ' + str(event.attributes.get('skip_reason') or 'no reason given')
        if event.kind == SpanKind.MODEL_CALL:
            usage, cost = generation_usage_details(event.attributes), generation_cost_details(event.attributes)
            if usage:
                update['usage_details'] = usage
            if cost:
                update['cost_details'] = cost
        return update

    @staticmethod
    def metadata_of(event):
        """The event's attributes plus where and how it ran, shown as the observation's metadata in Langfuse."""
        metadata = {'kind': event.kind, 'stage': event.stage, 'status': event.status,
                    'duration_seconds': event.duration_seconds}
        metadata.update(event.attributes)
        return {key: value for key, value in metadata.items() if value is not None}

    def trace_scope(self):
        """The SDK context manager that stamps the trace name, session id and tags on every observation created
        inside it. Entered around EVERY creation because it only reaches the thread that entered it (fact 3 of the
        module docstring)."""
        return self.propagate_attributes(trace_name=self.run_name, session_id=self.run_id[:TRACE_ATTRIBUTE_CHARS],
                                         tags=self.tags)

    def open_observation(self, span_id):
        """The open observation mirroring run-log span `span_id`, or None when this sink never saw it start."""
        if span_id is None:
            return None
        with self.lock:
            return self.observations.get(span_id)

    @staticmethod
    def end_unfinished(observation):
        try:
            observation.update(level='WARNING', status_message='unfinished: the run ended before this did')
        finally:
            observation.end()

    # ------------------------------------------------------------------ never fail the agent
    def safely(self, action, *arguments):
        try:
            action(*arguments)
        except Exception as error:  # noqa: BLE001 - tracing is best effort; the agent keeps running
            self.warn_once(error)

    def warn_once(self, error):
        """Print the first Langfuse error; stay silent afterwards (one broken call often means all of them break)."""
        with self.lock:
            if self.warned:
                return
            self.warned = True
        self.print_line('WARNING: Langfuse tracing failed (' + describe_error(error, ERROR_TEXT_LIMIT)
                        + '); the run continues and further Langfuse errors are not shown.')
