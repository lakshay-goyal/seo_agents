"""AgentRunObservability: switch the logging of one agent run on, and off again.

The parts already exist (shared/observability/); this class only puts them together for one run:

    observability = AgentRunObservability()
    with observability.observed_run('seo-pipeline', phase='analyze', attributes={'github_url': url}):
        ...run the pipeline...

    start(run_name, phase=..., attributes=...)
        1. create the run folder <SEO_RUN_LOG_DIR>/<run id>/
        2. build the AgentRunLogger with its sinks: the JSONL run log, the terminal lines (SEO_RUN_LOG_CONSOLE)
           and the Langfuse trace (only when Langfuse is configured)
        3. install it as the process-wide logger (get_agent_run_logger() now returns it)
        4. record every step_logger line (log / start / done) in the run log
        5. log every tool call (ToolCallInstrumentor)
        6. open the 'run' span that every other span of the run hangs under
    finish(error=None)
        remove the tool-call logging (it first reports the calls it only counted), close the 'run' span (status
        'error' when `error` is given), close the sinks, put the disabled logger back and print where the run
        folder is

Rules:
    - SEO_OBSERVABILITY=0: start() does nothing and returns the disabled logger; finish() does nothing.
    - One run at a time: a second start() (on this object, or while another object already logs a run in this
      process) joins the run in progress and returns its logger; only the object that started the run ends it.
    - Observability never stops the agent: every failure in start() / finish() is caught and printed as one
      WARNING line, and the run continues (without the part that failed).
"""

from contextlib import contextmanager

from seo_agents.agent_observability.tool_call_instrumentor import ToolCallInstrumentor
from seo_agents.shared.errors.error_reporting import describe_error
from seo_agents.shared.observability.agent_run_event import STATUS_ERROR, SpanKind
from seo_agents.shared.observability.agent_run_log_sinks import ConsoleLogSink, JsonlFileLogSink
from seo_agents.shared.observability.agent_run_logger import (AgentRunLogger, get_agent_run_logger,
                                                              reset_agent_run_logger, set_agent_run_logger)
from seo_agents.shared.observability.observability_settings import ObservabilitySettings
from seo_agents.shared.observability.payload_summarizer import PayloadSummarizer
from seo_agents.shared.workflow_support.step_logger import write_line

ERROR_TEXT_CHARS = 500


class DefaultTraceSinkFactory:
    """The trace sink used when none is injected: Langfuse. The Langfuse classes are imported only when a run
    starts, so this module imports without them."""

    def create(self, run_id, run_name, attributes=None):
        from seo_agents.external_service_clients.langfuse_tracing.langfuse_trace_sink_factory import (
            LangfuseTraceSinkFactory)
        return LangfuseTraceSinkFactory().create(run_id, run_name, attributes)


class AgentRunObservability:
    """Starts and ends the structured logging of one run (see the module docstring)."""

    def __init__(self, settings=None, trace_sink_factory=None, tool_call_instrumentor=None):
        """settings: ObservabilitySettings (default: from the environment, read once here);
        trace_sink_factory: object with create(run_id, run_name, attributes) -> AgentRunLogSink | None
        (default: Langfuse; None means 'no tracing backend configured');
        tool_call_instrumentor: object with install() / uninstall() (default: ToolCallInstrumentor over every
        registered tool, with the call limit from the settings)."""
        self.settings = settings or ObservabilitySettings.from_environment()
        self.trace_sink_factory = trace_sink_factory or DefaultTraceSinkFactory()
        self.tool_call_instrumentor = tool_call_instrumentor or ToolCallInstrumentor(
            call_limit=self.settings.tool_call_limit)
        self.logger = None          # the logger of the run this object started; None before start() and after finish()
        self.run_span = None        # the open 'run' span
        self.observed_logger = None  # the logger start() last returned when a run was logged (kept after finish())

    # ------------------------------------------------------------------ where the run is stored
    @property
    def run_id(self):
        """Id of the run this object started or joined; before start(), the id it will use."""
        return self.observed_logger.run_id if self.observed_logger is not None else self.settings.run_id

    @property
    def run_dir(self):
        """Folder of that run (run log, evaluation report); None when observability is switched off."""
        if self.observed_logger is not None:
            return self.observed_logger.run_dir
        return self.settings.run_dir if self.settings.enabled else None

    # ------------------------------------------------------------------ start / finish
    def start(self, run_name, *, phase, attributes=None):
        """Begin logging the run and return its logger (the disabled logger when observability is off or could
        not start)."""
        if self.logger is not None:    # start() was already called on this object: one run, one logger
            return self.logger
        active_logger = get_agent_run_logger()
        if active_logger.enabled:      # another object already logs a run in this process: join that run
            self.observed_logger = active_logger
            return active_logger
        if not self.settings.enabled:
            return active_logger
        try:
            self.logger = self.create_logger(run_name, attributes)
            set_agent_run_logger(self.logger)
            self.logger.attach_to_step_logger()
            self.tool_call_instrumentor.install()
            self.run_span = self.logger.start_span(SpanKind.RUN, run_name,
                                                   attributes={'phase': phase, **(attributes or {})})
            self.observed_logger = self.logger
        except Exception as error:  # noqa: BLE001 - the agent runs without a run log rather than not at all
            self.warn('the run log could not be started; the run continues without it', error)
            self.stop_logging()
        return get_agent_run_logger()

    def finish(self, *, error=None):
        """End the run started by start(); does nothing when this object did not start one.
        error: the exception (or text) that ended the run, if it failed."""
        if self.logger is None:
            return
        self.stop_logging(error)
        write_line('agent run log written to ' + str(self.settings.run_dir) + ' (run id ' + self.settings.run_id + ')')

    @contextmanager
    def observed_run(self, run_name, *, phase, attributes=None):
        """`with observability.observed_run(...) as logger:` start() ... finish(); an exception from the block is
        recorded on the 'run' span and raised again (a clean `sys.exit(0)` is not a failure)."""
        logger = self.start(run_name, phase=phase, attributes=attributes)
        try:
            yield logger
        except BaseException as error:
            exited_cleanly = isinstance(error, SystemExit) and error.code in (0, None)
            self.finish(error=None if exited_cleanly else error)
            raise
        else:
            self.finish()

    # ------------------------------------------------------------------ parts of start / finish
    def create_logger(self, run_name, attributes):
        """The AgentRunLogger of this run with its sinks: JSONL file, terminal (optional), trace backend (optional)."""
        settings = self.settings
        settings.run_dir.mkdir(parents=True, exist_ok=True)
        sinks = [JsonlFileLogSink(settings.run_log_path)]
        if settings.console:
            sinks.append(ConsoleLogSink())
        trace_sink = self.create_trace_sink(run_name, attributes)
        if trace_sink is not None:
            sinks.append(trace_sink)
        return AgentRunLogger(settings.run_id, sinks, run_dir=settings.run_dir,
                              summarizer=PayloadSummarizer(max_text_chars=settings.payload_chars))

    def create_trace_sink(self, run_name, attributes):
        """The trace sink of the factory, or None when there is none or it failed (the JSONL log is still written)."""
        try:
            return self.trace_sink_factory.create(self.settings.run_id, run_name, attributes)
        except Exception as error:  # noqa: BLE001 - tracing is optional; the local run log does not depend on it
            self.warn('tracing is off for this run', error)
            return None

    def stop_logging(self, error=None):
        """Undo everything start() set up, in this order; each step runs even when an earlier one fails.
        The tool-call logging goes first, while the 'run' span is still open, because it reports the calls it only
        counted ('tool_calls_suppressed' points)."""
        logger, run_span = self.logger, self.run_span
        self.logger, self.run_span = None, None
        self.safely('the tool-call logging could not be removed', self.tool_call_instrumentor.uninstall)
        if logger is not None and run_span is not None:
            self.safely('the run span could not be closed', lambda: logger.finish_span(
                run_span, status=None if error is None else STATUS_ERROR,
                error=None if error is None else self.error_text(error)))
        if logger is not None:
            self.safely('the run log sinks could not be closed', logger.close)
        self.safely('the process-wide logger could not be reset', reset_agent_run_logger)

    def safely(self, what_failed, step):
        """Run one set-up or shut-down step; a failure becomes one WARNING line instead of an exception."""
        try:
            step()
        except Exception as error:  # noqa: BLE001 - observability never stops the agent
            self.warn(what_failed, error)

    @staticmethod
    def error_text(error):
        """'<ExceptionType>: <message>' for an exception, the text itself for anything else."""
        if isinstance(error, BaseException):
            return describe_error(error, ERROR_TEXT_CHARS)
        return str(error)[:ERROR_TEXT_CHARS]

    @staticmethod
    def warn(what_failed, error):
        write_line('WARNING: agent run observability: ' + what_failed + ' (' + describe_error(error, 200) + ')')
