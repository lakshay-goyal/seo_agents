"""AgentRunLogger: the one class every part of the agent uses to say what it is doing.

It turns "a step started", "a tool was called", "the model answered" into AgentRunEvent objects (agent_run_event.py)
and hands each event to its sinks (agent_run_log_sinks.py): the JSONL run log, the terminal, Langfuse.

How code logs (the logger is process-wide; ask for it with get_agent_run_logger()):

    logger = get_agent_run_logger()

    with logger.span(SpanKind.TOOL_CALL, 'content_writer.write', input={'skill': 'page-plan'}) as span:
        answer = writer.write(...)             # an exception here finishes the span with status 'error' and re-raises
        span.set_output({'attempts': 2})       # optional: what came out
        span.add_attributes(tier='mid')        # optional: facts about the call

    logger.point(PointKind.VALIDATION_REJECTED, 'onpage:page-plan', message='title too long', attributes={...})

When start and end happen in two different functions (LangChain callbacks), use the explicit pair instead:

    handle = logger.start_span(SpanKind.MODEL_CALL, 'onpage:page-plan', input=messages)
    ...
    logger.finish_span(handle, output=text, attributes={'input_tokens': 812})

Parent of a span, in this order: the `parent_span_id` argument; else the span whose `with logger.span(...)` block
the current thread is inside (a contextvar); else the pipeline step that is running; else the run span. The last two
matter for worker threads: a thread pool does not inherit the contextvar, so a tool call made on a pool thread is
attached to the running pipeline step instead of floating free.

Until a run is configured (agent_observability/agent_run_observability.py) the process-wide logger is DISABLED:
every method is a cheap no-op and nothing is printed, so unit tests and library use behave exactly as before.

Logging never stops the agent: a sink that raises is reported once on the terminal and then ignored.
"""

from contextlib import contextmanager
from contextvars import ContextVar
from datetime import datetime, timezone
import threading
import time
import uuid

from seo_agents.shared.errors.error_reporting import describe_error
from seo_agents.shared.observability.agent_run_event import (EVENT_FINISHED, EVENT_POINT, EVENT_STARTED, STATUS_ERROR,
                                                             STATUS_OK, STATUS_SKIPPED, AgentRunEvent, PointKind, SpanKind)
from seo_agents.shared.observability.payload_summarizer import PayloadSummarizer
from seo_agents.shared.observability.secret_redactor import SecretRedactor
from seo_agents.shared.workflow_support.step_logger import (LINE_MESSAGE, LINE_OPERATION_FAILED, LINE_OPERATION_FINISHED,
                                                            LINE_OPERATION_STARTED, add_log_listener, remove_log_listener,
                                                            write_line)

ERROR_TEXT_LIMIT = 500

# The span the current thread is inside (set by `with logger.span(...)`); None outside any span.
CURRENT_SPAN_ID = ContextVar('seo_agents_current_span_id', default=None)


def new_run_id():
    """'20261110T091502Z-3f9a1c2b': sortable by time, unique enough for one machine."""
    return datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ') + '-' + uuid.uuid4().hex[:8]


def utc_timestamp_with_milliseconds():
    return datetime.now(timezone.utc).isoformat(timespec='milliseconds')


class AgentRunSpanHandle:
    """What start_span() returns and `with logger.span(...) as span` yields: the open span, plus the output,
    attributes and status the code inside wants recorded when the span finishes."""

    def __init__(self, span_id, parent_span_id, kind, name, attributes=None):
        self.span_id = span_id
        self.parent_span_id = parent_span_id
        self.kind = kind
        self.name = name
        self.attributes = dict(attributes or {})
        self.started_clock = time.perf_counter()
        self.output = None
        self.status = None      # None = decided when the span finishes (ok, or error when an exception escaped)
        self.error = None
        self.finished = False

    def set_output(self, output):
        self.output = output

    def add_attributes(self, **attributes):
        self.attributes.update(attributes)

    def mark_error(self, error_text):
        """Finish with status 'error' although no exception escaped (the code caught the failure itself)."""
        self.status = STATUS_ERROR
        self.error = str(error_text)

    def mark_skipped(self, reason):
        """Finish with status 'skipped' (the step decided there was nothing to do)."""
        self.status = STATUS_SKIPPED
        self.attributes['skip_reason'] = str(reason)


class AgentRunLogger:
    """Collects the events of one run and writes them to its sinks. Thread-safe."""

    def __init__(self, run_id=None, sinks=(), *, enabled=True, redactor=None, summarizer=None, run_dir=None):
        self.run_id = run_id or new_run_id()
        self.run_dir = run_dir             # folder of this run (run log, evaluation report); None = nothing on disk
        self.sinks = list(sinks)
        self.enabled = enabled
        self.redactor = redactor or SecretRedactor()
        self.summarizer = summarizer or PayloadSummarizer()
        self.lock = threading.Lock()
        self.sequence = 0
        self.run_span_id = None            # the open 'run' span (fallback parent)
        self.active_step_name = None       # the pipeline step running now -> `stage` of every event
        self.active_step_span_id = None    # ... and the fallback parent for worker threads
        self.open_operations = {}          # (thread id, name) -> [handles] for step_logger start()/done() pairs
        self.failed_sinks = set()
        self.reported_event_build_failure = False
        self.listening_to_step_logger = False

    # ------------------------------------------------------------------ sinks
    def add_sink(self, sink):
        with self.lock:
            self.sinks.append(sink)

    def close(self):
        """Stop listening to the step logger and close every sink (call once, at the end of the run)."""
        self.detach_from_step_logger()
        for sink in list(self.sinks):
            self.safely(sink, sink.close)

    # ------------------------------------------------------------------ spans
    @contextmanager
    def span(self, kind, name, *, input=None, attributes=None):
        """Log a started event, run the block, log the finished event (status 'error' + re-raise on an exception).
        Spans opened inside the block (same thread) become children of this one."""
        handle = self.start_span(kind, name, input=input, attributes=attributes)
        token = CURRENT_SPAN_ID.set(handle.span_id) if handle.span_id else None
        try:
            yield handle
        except BaseException as error:
            self.finish_span(handle, status=STATUS_ERROR, error=describe_error(error, ERROR_TEXT_LIMIT))
            raise
        else:
            self.finish_span(handle)
        finally:
            if token is not None:
                CURRENT_SPAN_ID.reset(token)

    def start_span(self, kind, name, *, input=None, attributes=None, parent_span_id=None):
        """Log a started event and return the handle to pass to finish_span(). Does not change the current span of
        the thread; use `with logger.span(...)` when the work happens inside one block."""
        if not self.enabled:
            return AgentRunSpanHandle(None, None, kind, name, attributes)
        handle = AgentRunSpanHandle(uuid.uuid4().hex[:16], parent_span_id or self.current_parent_span_id(), kind, name,
                                    attributes)
        if kind == SpanKind.RUN:
            self.run_span_id = handle.span_id
        if kind == SpanKind.PIPELINE_STEP:
            self.active_step_name, self.active_step_span_id = name, handle.span_id
        self.emit(EVENT_STARTED, kind, name, span_id=handle.span_id, parent_span_id=handle.parent_span_id, input=input,
                  attributes=handle.attributes)
        return handle

    def finish_span(self, handle, *, status=None, output=None, error=None, attributes=None):
        """Log the finished event of `handle` (once; a second call is ignored).
        status: explicit argument, else what the handle was marked with, else 'ok'."""
        if handle.span_id is None or handle.finished:
            return
        handle.finished = True
        handle.attributes.update(attributes or {})
        final_status = status or handle.status or STATUS_OK
        self.emit(EVENT_FINISHED, handle.kind, handle.name, span_id=handle.span_id, parent_span_id=handle.parent_span_id,
                  status=final_status, duration_seconds=round(time.perf_counter() - handle.started_clock, 3),
                  output=handle.output if output is None else output, error=error or handle.error,
                  attributes=handle.attributes)
        if handle.kind == SpanKind.PIPELINE_STEP and handle.span_id == self.active_step_span_id:
            self.active_step_name, self.active_step_span_id = None, None
        if handle.kind == SpanKind.RUN and handle.span_id == self.run_span_id:
            self.run_span_id = None

    def current_parent_span_id(self):
        return CURRENT_SPAN_ID.get() or self.active_step_span_id or self.run_span_id

    # ------------------------------------------------------------------ point events
    def point(self, kind, name, *, message=None, attributes=None):
        """Log something that happened at one instant (a rejected answer, a retry, a note)."""
        if not self.enabled:
            return
        self.emit(EVENT_POINT, kind, name, parent_span_id=self.current_parent_span_id(), message=message,
                  attributes=attributes)

    # ------------------------------------------------------------------ the step logger's lines
    def attach_to_step_logger(self):
        """Record every step_logger line (log / start / done) as an event from now on."""
        if self.enabled and not self.listening_to_step_logger:
            add_log_listener(self.record_step_logger_line)
            self.listening_to_step_logger = True

    def detach_from_step_logger(self):
        remove_log_listener(self.record_step_logger_line)
        self.listening_to_step_logger = False

    def record_step_logger_line(self, line_kind, text, seconds):
        """log() -> a 'message' point; start() / done() -> an 'operation' span (paired by thread and name)."""
        if line_kind == LINE_MESSAGE:
            self.point(PointKind.MESSAGE, 'log', message=text)
            return
        key = (threading.get_ident(), text)
        if line_kind == LINE_OPERATION_STARTED:
            handle = self.start_span(SpanKind.OPERATION, text)
            with self.lock:
                self.open_operations.setdefault(key, []).append(handle)
            return
        if line_kind in (LINE_OPERATION_FINISHED, LINE_OPERATION_FAILED):
            with self.lock:
                handles = self.open_operations.get(key) or []
                handle = handles.pop() if handles else None
                if not handles:
                    self.open_operations.pop(key, None)
            failed = line_kind == LINE_OPERATION_FAILED
            if handle is None:   # a done() whose start() ran on another thread or before logging began
                self.point(PointKind.MESSAGE, 'log', message=('FAILED ' if failed else 'DONE ') + text,
                           attributes={'seconds': seconds})
                return
            self.finish_span(handle, status=STATUS_ERROR if failed else STATUS_OK,
                             error='operation failed' if failed else None)

    # ------------------------------------------------------------------ building and writing one event
    def emit(self, event_type, kind, name, *, span_id=None, parent_span_id=None, status=None, duration_seconds=None,
             message=None, input=None, output=None, error=None, attributes=None):
        """Build one event and hand it to every sink. Never raises: a value that cannot be summarised costs that
        one event (reported once on the terminal), not the step that was being logged."""
        if not self.enabled:
            return None
        try:
            event = self.build_event(event_type, kind, name, span_id=span_id, parent_span_id=parent_span_id,
                                     status=status, duration_seconds=duration_seconds, message=message, input=input,
                                     output=output, error=error, attributes=attributes)
        except Exception as build_error:  # noqa: BLE001 - logging is best effort; the agent keeps running
            self.report_event_build_failure(build_error)
            return None
        for sink in list(self.sinks):
            self.safely(sink, sink.write, event)
        return event

    def build_event(self, event_type, kind, name, *, span_id, parent_span_id, status, duration_seconds, message, input,
                    output, error, attributes):
        """Summarise and redact the payloads, then number the event (the lock keeps sequence numbers in order)."""
        redact, summarize = self.redactor.redact, self.summarizer.summarize
        message = None if message is None else redact(self.summarizer.shorten(str(message), self.summarizer.max_text_chars))
        input = None if input is None else redact(summarize(input))
        output = None if output is None else redact(summarize(output))
        error = None if error is None else redact(str(error)[:ERROR_TEXT_LIMIT * 2])
        attributes = redact(summarize(dict(attributes))) if attributes else {}
        if not isinstance(attributes, dict):   # too large: the summariser returned shortened text
            attributes = {'summary': attributes}
        with self.lock:
            self.sequence += 1
            return AgentRunEvent(
                run_id=self.run_id, sequence=self.sequence, timestamp=utc_timestamp_with_milliseconds(),
                event_type=event_type, kind=kind, name=str(name), span_id=span_id, parent_span_id=parent_span_id,
                stage=self.active_step_name, status=status, duration_seconds=duration_seconds, message=message,
                input=input, output=output, error=error, attributes=attributes)

    def report_event_build_failure(self, error):
        if not self.reported_event_build_failure:
            self.reported_event_build_failure = True
            write_line('WARNING: a run log event could not be built and was dropped: ' + describe_error(error, 200))

    def safely(self, sink, action, *arguments):
        """Run one sink method; a failing sink is reported once and skipped afterwards."""
        if id(sink) in self.failed_sinks:
            return
        try:
            action(*arguments)
        except Exception as error:  # noqa: BLE001 - logging is best effort; the agent keeps running
            self.failed_sinks.add(id(sink))
            write_line('WARNING: run log sink ' + type(sink).__name__ + ' disabled after an error: '
                       + describe_error(error, 200))


# ---------------------------------------------------------------------- the process-wide logger
class ProcessAgentRunLogger:
    """Holds the logger of the run in progress. Disabled (no-op) until a run is configured."""

    def __init__(self):
        self.logger = AgentRunLogger(run_id='not-configured', enabled=False)

    def get(self):
        return self.logger

    def set(self, logger):
        """Install `logger` as the process-wide logger; returns the previous one (so tests can restore it)."""
        previous, self.logger = self.logger, logger
        return previous

    def reset(self):
        """Back to the disabled logger (end of a run, test teardown)."""
        return self.set(AgentRunLogger(run_id='not-configured', enabled=False))


PROCESS_AGENT_RUN_LOGGER = ProcessAgentRunLogger()


def get_agent_run_logger():
    """The logger of the run in progress (a disabled, no-op logger when no run was configured)."""
    return PROCESS_AGENT_RUN_LOGGER.get()


def set_agent_run_logger(logger):
    return PROCESS_AGENT_RUN_LOGGER.set(logger)


def reset_agent_run_logger():
    return PROCESS_AGENT_RUN_LOGGER.reset()
