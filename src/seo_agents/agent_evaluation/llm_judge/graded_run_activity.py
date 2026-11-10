"""GradedRunActivity: the part of a run log that belongs to the AGENT, without the evaluation's own activity.

The evaluators run as pipeline step 8 ('evaluate') while the run logger is still recording. So by the time a judge
evaluator reads the log, the log already contains the evaluation itself: 'evaluation' spans, and the judge's own
model calls (label 'evals:<rubric>'). A judge that reads those would be grading its own work, and every extra judge
call would change the next verdict. Everything a judge sees therefore goes through this filter first.

An event or span is evaluation activity when ANY of these holds:
    its stage is 'evaluate'                       (emitted while step 8 was running)
    its kind is 'evaluation'                      (an evaluator span)
    its name or its `label` attribute starts with 'evals:'   (a judge model call or a rejected judge answer, also
                                                  when the evaluation was run later from the command line)

    is_evaluation_activity(item)     item: an AgentRunEvent or an AgentRunSpan
    GradedRunActivity(run)           spans(), point_events(), events_in_log_order(), wall_clock_seconds()
"""

from seo_agents.agent_evaluation.agent_run_record.agent_run_record import parse_timestamp
from seo_agents.shared.observability.agent_run_event import EVENT_FINISHED, EVENT_POINT, SpanKind

EVALUATION_STAGE = 'evaluate'
EVALUATION_LABEL_PREFIX = 'evals:'


def is_evaluation_activity(item):
    """True when the event / span was produced by the evaluation (see the module docstring)."""
    label = str((item.attributes or {}).get('label') or '')
    return (item.stage == EVALUATION_STAGE or item.kind == SpanKind.EVALUATION
            or str(item.name).startswith(EVALUATION_LABEL_PREFIX) or label.startswith(EVALUATION_LABEL_PREFIX))


class GradedRunActivity:
    """A view of one AgentRunRecord that leaves the evaluation's own events out."""

    def __init__(self, run):
        self.run = run

    def spans(self, kind=None, stage=None):
        """The agent's spans in start order, filtered by kind / stage (None = any)."""
        return [span for span in self.run.spans(kind=kind, stage=stage) if not is_evaluation_activity(span)]

    def point_events(self, kind=None, stage=None):
        return [event for event in self.run.point_events(kind=kind, stage=stage) if not is_evaluation_activity(event)]

    def events_in_log_order(self):
        """(position in the log, event) for every event of the agent."""
        return [(position, event) for position, event in enumerate(self.run.events) if not is_evaluation_activity(event)]

    def has_activity(self):
        return any(event.event_type == EVENT_POINT or event.kind != SpanKind.RUN
                   for _, event in self.events_in_log_order())

    def wall_clock_seconds(self):
        """Seconds between the agent's first and last event (None when the timestamps are unusable). The end of the
        run span is left out: the run closes AFTER the evaluation, so it would add the evaluation's own time."""
        moments = [parse_timestamp(event.timestamp) for _, event in self.events_in_log_order()
                   if not (event.kind == SpanKind.RUN and event.event_type == EVENT_FINISHED)]
        moments = [moment for moment in moments if moment]
        if len(moments) < 2:
            return None
        return round((max(moments) - min(moments)).total_seconds(), 3)
