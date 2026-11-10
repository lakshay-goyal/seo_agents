"""Small functions the trajectory evaluators share, so no evaluator copies another one's filtering or formatting.

Which part of the log belongs to the agent
    belongs_to_the_agent(item)            False for spans / events of the 'evaluate' step: the evaluators judge the
                                          agent (steps 1-7), never their own earlier run, so evaluating a run twice
                                          gives the same answer
    agent_spans(run, kind)                run.spans(kind) without the evaluation step
    agent_pipeline_steps(run)             the pipeline step spans 'clone' .. 'bundle' that were logged
    agent_point_events(run, kind)         run.point_events(kind) without the evaluation step
    unfinished_agent_spans(run)           spans that never finished, apart from the ones a running evaluation keeps
                                          open (ids_of_spans_around_a_running_evaluation)

Reasons an evaluator gives for being skipped
    NO_PIPELINE_STEPS_REASON, EMPTY_LOG_REASON

Time
    span_seconds(span)                    duration of a span (its own duration, else finished_at - started_at)
    events_by_process(events)             the log split where the sequence number restarts (a second process
                                          appended its events to the same file)
    agent_wall_clock_seconds(run)         seconds the agent was running (evaluation time and the gap between two
                                          processes are not counted)

Text
    step_is_optional(step), ratio(part, whole), counted(count, noun), short_text(value, limit), span_reference(span)
"""

import json

from seo_agents.agent_evaluation.agent_run_record.agent_run_record import parse_timestamp
from seo_agents.shared.observability.agent_run_event import OPTIONAL_PIPELINE_STEPS, PIPELINE_STEP_NAMES, SpanKind

EVALUATE_STEP_NAME = 'evaluate'
AGENT_PIPELINE_STEP_NAMES = tuple(name for name in PIPELINE_STEP_NAMES if name != EVALUATE_STEP_NAME)
NO_PIPELINE_STEPS_REASON = 'the run log has no pipeline steps (a single-stage CLI run, or nothing was logged)'
EMPTY_LOG_REASON = 'the run log is empty'


# ---------------------------------------------------------------------- which part of the log belongs to the agent
def belongs_to_the_agent(item):
    """`item` is an AgentRunSpan or an AgentRunEvent (both have kind, name and stage)."""
    is_the_evaluate_step = item.kind == SpanKind.PIPELINE_STEP and item.name == EVALUATE_STEP_NAME
    return item.stage != EVALUATE_STEP_NAME and not is_the_evaluate_step


def agent_spans(run, kind):
    return [span for span in run.spans(kind=kind) if belongs_to_the_agent(span)]


def agent_pipeline_steps(run):
    return agent_spans(run, SpanKind.PIPELINE_STEP)


def agent_point_events(run, kind):
    return [event for event in run.point_events(kind=kind) if belongs_to_the_agent(event)]


def unfinished_agent_spans(run):
    """Spans that should have finished and did not. While the evaluators run inside the pipeline, some spans are
    open for a good reason and are left out: the run span and the 'evaluate' step (run.unfinished_spans() drops
    those), the spans opened inside that step (its START / DONE operation), and any span that encloses it."""
    still_running = ids_of_spans_around_a_running_evaluation(run)
    return [span for span in run.unfinished_spans() if belongs_to_the_agent(span) and span.span_id not in still_running]


def ids_of_spans_around_a_running_evaluation(run):
    """The ids of every ancestor of an 'evaluate' step that has not finished yet."""
    ids = set()
    for step in run.spans(kind=SpanKind.PIPELINE_STEP, name=EVALUATE_STEP_NAME):
        ancestor = None if step.finished else run.parent_of(step)
        while ancestor is not None and ancestor.span_id not in ids:
            ids.add(ancestor.span_id)
            ancestor = run.parent_of(ancestor)
    return ids


def step_is_optional(step):
    """The step's own `optional` attribute; a log without it falls back to the names in agent_run_event.py."""
    optional = step.attribute('optional')
    return optional if isinstance(optional, bool) else step.name in OPTIONAL_PIPELINE_STEPS


# ---------------------------------------------------------------------- time
def span_seconds(span):
    """Seconds a span took, or None when it never finished or the log holds neither a duration nor usable timestamps."""
    if isinstance(span.duration_seconds, (int, float)):
        return float(span.duration_seconds)
    started, finished = parse_timestamp(span.started_at), parse_timestamp(span.finished_at)
    return (finished - started).total_seconds() if started and finished else None


def events_by_process(events):
    """[[events of process 1], [events of process 2], ...]: a sequence number that does not grow starts a new process."""
    processes = []
    previous_sequence = None
    for event in events:
        if previous_sequence is None or event.sequence <= previous_sequence:
            processes.append([])
        processes[-1].append(event)
        previous_sequence = event.sequence
    return processes


def agent_wall_clock_seconds(run):
    """First to last agent event, added up per process; None when no process has two usable timestamps."""
    total = None
    for events in events_by_process(run.events):
        moments = [parse_timestamp(event.timestamp) for event in events if belongs_to_the_agent(event)]
        moments = [moment for moment in moments if moment]
        if len(moments) >= 2:
            total = (total or 0.0) + (max(moments) - min(moments)).total_seconds()
    return None if total is None else round(total, 3)


# ---------------------------------------------------------------------- text
def ratio(part, whole):
    """part / whole, and 0.0 when there is nothing to divide by."""
    return part / whole if whole else 0.0


def counted(count, noun):
    """'1 step', '2 steps'."""
    return str(count) + ' ' + noun + ('' if count == 1 else 's')


def short_text(value, limit=200):
    """Any value as one line of at most `limit` characters (dicts and lists as JSON with sorted keys)."""
    text = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False, default=str, sort_keys=True)
    text = ' '.join(text.split())
    return text if len(text) <= limit else text[:limit] + '...'


def span_reference(span):
    """Where a finding was seen: enough to find the span in agent_run_log.jsonl."""
    reference = {'kind': span.kind, 'name': span.name, 'stage': span.stage, 'status': span.status}
    if span.error:
        reference['error'] = short_text(span.error)
    return reference
