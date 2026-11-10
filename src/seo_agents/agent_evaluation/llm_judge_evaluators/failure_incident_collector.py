"""FailureIncidentCollector: every failure of a run, each with what surrounded it and what the agent did next.

To judge error RECOVERY the judge needs more than "tool X failed": it needs the story around the failure. One
INCIDENT is that story for one failure:

    {'failure': 'tool_call public_web_page_client.fetch ERROR 0.1s: TimeoutError: slow',
     'kind': 'tool_call', 'name': 'public_web_page_client.fetch', 'stage': 'offpage',
     'occurrences': 3,                                   identical failures (same kind, name and error) are told once
     'enclosing_spans': [{'kind': 'workflow_node', 'name': 'offpage.discover', 'status': 'ok'},
                         {'kind': 'pipeline_step', 'name': 'offpage', 'status': 'ok'}],
                                                         innermost first: 'ok' = the failure was absorbed there,
                                                         'error' = it travelled up and failed that span too
     'events_before': [...up to 3 lines...],             what finished or was logged just before
     'events_after': [...up to 6 lines...],              what finished or was logged just after (the retry, the
                                                         fallback, the next rejection, the step failing)
     'next_call_with_same_name': 'ok' | 'error' | 'unfinished' | None}     None = it was never tried again

What counts as a failure: a span that finished with status error, a span that never finished (a crash or a hang),
a rejected model answer (validation_rejected) and a provider error (provider_error). When a failure travels up
(tool -> node -> step all end in error) only the INNERMOST span is an incident; the outer ones appear in its
`enclosing_spans`. The evaluation's own activity is never included.

    RunMoment                   one line of the flat "what happened, in order" list the windows are cut from
    FailureIncidentCollector    incidents(run) -> list of incident dicts, in log order; failure_totals(run)
"""

from dataclasses import dataclass

from seo_agents.agent_evaluation.llm_judge.graded_run_activity import GradedRunActivity
from seo_agents.agent_evaluation.llm_judge.run_timeline_formatter import RunTimelineFormatter
from seo_agents.shared.observability.agent_run_event import EVENT_FINISHED, EVENT_POINT, EVENT_STARTED, PointKind, SpanKind

EVENTS_BEFORE = 3
EVENTS_AFTER = 6
SAME_ERROR_CHARS = 80            # two failures are "identical" when kind, name and this much of the error match
FAILURE_POINT_KINDS = (PointKind.VALIDATION_REJECTED, PointKind.PROVIDER_ERROR)


@dataclass
class RunMoment:
    position: int                # index of the event in the run log
    text: str                    # the line shown to the judge
    span: object = None          # AgentRunSpan, when the moment is a span ending (or a span that never ended)
    point: object = None         # AgentRunEvent, when the moment is a point event
    is_failure: bool = False

    @property
    def kind(self):
        return self.span.kind if self.span else self.point.kind

    @property
    def name(self):
        return self.span.name if self.span else self.point.name

    @property
    def stage(self):
        return self.span.stage if self.span else self.point.stage

    @property
    def error_text(self):
        if self.span:
            return self.span.error or self.span.status
        return self.point.message or ''


def span_broke(span):
    """True for a span that ended in error or never ended (the run span stays open during the evaluation: not a crash)."""
    return span.failed or (not span.finished and span.kind != SpanKind.RUN)


class FailureIncidentCollector:
    """Builds the incidents of an AgentRunRecord."""

    def __init__(self, timeline_formatter=None):
        self.formatter = timeline_formatter or RunTimelineFormatter()

    def incidents(self, run):
        """One incident per distinct failure, in the order the failures happened."""
        activity = GradedRunActivity(run)
        moments = self.moments(run, activity)
        incidents = {}
        for index, moment in enumerate(moments):
            if not moment.is_failure:
                continue
            key = (moment.kind, moment.name, moment.error_text[:SAME_ERROR_CHARS])
            if key in incidents:
                incidents[key]['occurrences'] += 1
            else:
                incidents[key] = self.incident(run, activity, moments, index)
        return list(incidents.values())

    def failure_totals(self, run):
        """Counts of every kind of failure in the run (the judge sees a sample; these are the real totals)."""
        activity = GradedRunActivity(run)
        spans = activity.spans()
        return {'failed_spans': sum(1 for span in spans if span.failed),
                'unfinished_spans': sum(1 for span in spans if not span.finished and span.kind != SpanKind.RUN),
                'rejected_model_answers': len(activity.point_events(kind=PointKind.VALIDATION_REJECTED)),
                'provider_errors': len(activity.point_events(kind=PointKind.PROVIDER_ERROR))}

    # ------------------------------------------------------------------ the flat list of moments
    def moments(self, run, activity):
        """What happened, in log order: every span ending, every span that never ended, every notable point."""
        outer_failures = self.spans_with_a_broken_descendant(run, activity)
        moments = []
        for position, event in activity.events_in_log_order():
            if event.event_type == EVENT_POINT:
                if self.formatter.shows_point(event):
                    moments.append(RunMoment(position, self.formatter.point_text(event), point=event,
                                             is_failure=event.kind in FAILURE_POINT_KINDS))
                continue
            span = run.spans_by_id.get(event.span_id)
            if span is None:
                continue
            ended_here = event.event_type == EVENT_FINISHED
            never_ended = event.event_type == EVENT_STARTED and not span.finished and span.kind != SpanKind.RUN
            if ended_here or never_ended:
                moments.append(RunMoment(position, self.formatter.span_text(span), span=span,
                                         is_failure=span_broke(span) and span.span_id not in outer_failures))
        return moments

    @staticmethod
    def spans_with_a_broken_descendant(run, activity):
        """Ids of the spans that contain a broken span: their own error is the inner failure travelling up."""
        outer = set()
        for span in activity.spans():
            if not span_broke(span):
                continue
            parent = run.parent_of(span)
            while parent is not None and parent.span_id not in outer:
                outer.add(parent.span_id)
                parent = run.parent_of(parent)
        return outer

    # ------------------------------------------------------------------ one incident
    def incident(self, run, activity, moments, index):
        moment = moments[index]
        return {'failure': moment.text, 'kind': moment.kind, 'name': moment.name, 'stage': moment.stage,
                'occurrences': 1,
                'enclosing_spans': self.enclosing_spans(run, moment),
                'events_before': [earlier.text for earlier in moments[max(0, index - EVENTS_BEFORE):index]],
                'events_after': [later.text for later in moments[index + 1:index + 1 + EVENTS_AFTER]],
                'next_call_with_same_name': self.next_call_with_same_name(activity, moment)}

    @staticmethod
    def enclosing_spans(run, moment):
        """The spans around the failure, innermost first (the run span is left out)."""
        parent = run.parent_of(moment.span) if moment.span else run.spans_by_id.get(moment.point.parent_span_id)
        enclosing, seen = [], set()
        while parent is not None and parent.span_id not in seen:
            if parent.kind != SpanKind.RUN:
                enclosing.append({'kind': parent.kind, 'name': parent.name, 'status': parent.status})
            seen.add(parent.span_id)
            parent = run.parent_of(parent)
        return enclosing

    @staticmethod
    def next_call_with_same_name(activity, moment):
        """Status of the next span with the same name that started after the failure (None = never tried again).
        A rejected answer or a provider error is named after its model label, so its "next call" is a model call."""
        kind = moment.span.kind if moment.span else SpanKind.MODEL_CALL
        position = moment.span.start_sequence if moment.span else moment.position
        for span in activity.spans(kind=kind):
            if span.name == moment.name and span.start_sequence > position:
                return span.status
        return None
