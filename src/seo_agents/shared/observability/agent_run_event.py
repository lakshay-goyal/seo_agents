"""AgentRunEvent: one line of the agent run log. This module is the CONTRACT between the code that writes the log
(AgentRunLogger and the instrumentation around steps, nodes, tools and model calls) and the code that reads it
(agent_evaluation/: the evaluators and the LLM judge).

A run log is a list of events. There are only three event types:

    started    something began            (carries span_id, parent_span_id, input)
    finished   the same thing ended       (same span_id; carries status, duration_seconds, output, error)
    point      something happened at one instant (a log line, a rejected answer, a retry)

A `started` + `finished` pair with the same span_id is a SPAN. `kind` says what the span (or point) is about:

    span kind        name                                  attributes (all optional unless marked *)
    ---------------  ------------------------------------  ----------------------------------------------------------
    run              'seo-pipeline' | '<stage> cli'        phase* ('analyze' | 'publish' | 'all' | 'cli'), github_url,
                                                           site_url, build, render
    pipeline_step    one of PIPELINE_STEP_NAMES            label* ('4/8 keyword research'), optional* (bool: the run
                                                           continues when this step fails)
    workflow_node    '<workflow>.<node>'                   workflow*, node*, agent_key* (the AGENT_TOOLS key of the
                                                           node in shared/config/agent_tool_registry.py)
    tool_call        '<tool>.<method>'                     tool* (a TOOL_CLASSES key), method*, tool_class,
                                                           agent_key (of the workflow node that called it, if known)
    model_call       the model label ('onpage:page-plan')  model*, tier, label, input_tokens, output_tokens,
                                                           cached_input_tokens, cost_usd, finish_reason
                                                           input = the messages sent, output = the completion text
    operation        the text given to start() / done()    (a start()/done() pair of shared/workflow_support/step_logger)
    evaluation       the evaluator name                    outcome, score, method ('deterministic' | 'llm_judge')

    point kind              name                           attributes
    ----------------------  -----------------------------  -----------------------------------------------------------
    message                 'log'                          (message = the log line)
    validation_rejected     '<writer>:<skill>'             writer, skill, attempt, tier, feedback
    provider_error          the provider / model label     error_kind ('auth' | 'transport'), attempt
    tool_calls_suppressed   '<tool>.<method>'              tool, method, suppressed_calls (calls made after the per-method
                                                           detail limit; they ran, only their individual events were dropped)
    step_error              the pipeline step name         error (an optional step failed and the run continued)

`stage` on every event is the pipeline step that was running when it was emitted (None outside a step).
`status` on a finished event is STATUS_OK, STATUS_ERROR or STATUS_SKIPPED.
"""

from dataclasses import dataclass, field, fields

EVENT_STARTED = 'started'
EVENT_FINISHED = 'finished'
EVENT_POINT = 'point'
EVENT_TYPES = (EVENT_STARTED, EVENT_FINISHED, EVENT_POINT)

STATUS_OK = 'ok'
STATUS_ERROR = 'error'
STATUS_SKIPPED = 'skipped'

# The pipeline steps in run order (seo_pipeline/seo_pipeline_orchestrator.py). 'evaluate' is the step that runs the
# evaluators themselves, so evaluators judge the first seven.
PIPELINE_STEP_NAMES = ('clone', 'install', 'explore', 'keywords', 'onpage', 'offpage', 'bundle', 'evaluate')
REQUIRED_PIPELINE_STEPS = ('clone', 'install', 'explore', 'bundle')     # an exception here stops the run
OPTIONAL_PIPELINE_STEPS = ('keywords', 'onpage', 'offpage', 'evaluate')  # a failure is recorded, the run continues


class SpanKind:
    """Values of AgentRunEvent.kind for started / finished events."""

    RUN = 'run'
    PIPELINE_STEP = 'pipeline_step'
    WORKFLOW_NODE = 'workflow_node'
    TOOL_CALL = 'tool_call'
    MODEL_CALL = 'model_call'
    OPERATION = 'operation'
    EVALUATION = 'evaluation'


class PointKind:
    """Values of AgentRunEvent.kind for point events."""

    MESSAGE = 'message'
    VALIDATION_REJECTED = 'validation_rejected'
    PROVIDER_ERROR = 'provider_error'
    TOOL_CALLS_SUPPRESSED = 'tool_calls_suppressed'
    STEP_ERROR = 'step_error'


@dataclass(frozen=True)
class AgentRunEvent:
    """One line of the run log (see the module docstring for what each field means per kind)."""

    run_id: str
    sequence: int                        # 1, 2, 3 ... in the order this process emitted them
    timestamp: str                       # UTC, ISO 8601 with milliseconds ('2026-11-10T09:15:02.113+00:00')
    event_type: str                      # EVENT_STARTED | EVENT_FINISHED | EVENT_POINT
    kind: str                            # a SpanKind or PointKind value
    name: str
    span_id: str | None = None           # started / finished only
    parent_span_id: str | None = None    # the span this one happened inside
    stage: str | None = None             # the pipeline step running at that moment
    status: str | None = None            # finished only
    duration_seconds: float | None = None  # finished only
    message: str | None = None           # human-readable text (point events, optional elsewhere)
    input: object = None                 # started: a summary of what went in
    output: object = None                # finished: a summary of what came out
    error: str | None = None             # finished with STATUS_ERROR: '<ExceptionType>: <message>'
    attributes: dict = field(default_factory=dict)

    def to_json_dict(self):
        """The event as a JSON-ready dict; empty fields are left out so a log line stays short."""
        data = {}
        for spec in fields(self):
            value = getattr(self, spec.name)
            if value is None or value == {} or value == []:
                continue
            data[spec.name] = value
        return data

    @classmethod
    def from_json_dict(cls, data):
        """Build an event from one parsed log line. Unknown keys are ignored and missing ones get a default, so an
        older or hand-written log still loads."""
        known = {spec.name for spec in fields(cls)}
        values = {key: value for key, value in dict(data).items() if key in known}
        values.setdefault('run_id', '')
        values.setdefault('sequence', 0)
        values.setdefault('timestamp', '')
        values.setdefault('event_type', EVENT_POINT)
        values.setdefault('kind', PointKind.MESSAGE)
        values.setdefault('name', '')
        if not isinstance(values.get('attributes'), dict):
            values['attributes'] = {}
        return cls(**values)
