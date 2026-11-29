"""RunLogIntegrityEvaluator: can the run log itself be trusted?

Every other evaluator reads the log, so a damaged log makes their verdicts worth less. Five checks; the score is the
share of them that held:

    well-formed lines     no line of agent_run_log.jsonl was unreadable JSON (a write cut off by a kill)
    spans finished        every span that started also finished (the run span and the evaluation that is running
                          right now are allowed to be open)
    spans started         no `finished` event without its `started` event (a log that begins mid-run)
    parents known         every parent_span_id points at a span that is in the log
    time moves forward    inside one process no event is older than the event before it, and every event has a
                          readable timestamp (a new process is recognised by its sequence number starting over)

An EMPTY log fails with score 0 and one clear message, because the usual cause is simply that logging was off.
"""

from seo_agents.agent_evaluation.agent_run_record.agent_run_record import parse_timestamp
from seo_agents.agent_evaluation.evaluation_domain_models import SEVERITY_CRITICAL, EvaluationCategory
from seo_agents.agent_evaluation.evaluation_framework.base_evaluator import BaseEvaluator
from seo_agents.agent_evaluation.trajectory_evaluators.evaluator_helpers import (counted, events_by_process,
                                                                                 span_reference, unfinished_agent_spans)
from seo_agents.shared.observability.agent_run_event import EVENT_FINISHED, EVENT_STARTED

EXAMPLES_SHOWN = 5
CHECK_NAMES = ('well-formed lines', 'spans finished', 'spans started', 'parents known', 'time moves forward')


class RunLogIntegrityEvaluator(BaseEvaluator):
    name = 'run_log_integrity'
    category = EvaluationCategory.LOG_INTEGRITY
    description = ('The run log is complete and consistent: no unreadable line, no span left open, no span or parent '
                   'missing, no timestamp going backwards.')

    def evaluate(self, run):
        if not run.events:
            return self.failed(
                'nothing was logged: is SEO_OBSERVABILITY on?', score=0.0,
                findings=[self.finding('the run log holds no events', severity=SEVERITY_CRITICAL,
                                       evidence={'malformed_log_lines': run.malformed_log_lines})],
                suggestions=['Run the agent with SEO_OBSERVABILITY=1 (the default) and evaluate the run folder it '
                             'prints at the end; without a run log no evaluator has anything to read.'],
                details={'events': 0, 'malformed_log_lines': run.malformed_log_lines})
        findings = [finding for finding in (self.malformed_line_finding(run), self.unfinished_span_finding(run),
                                            self.finished_without_started_finding(run),
                                            self.unknown_parent_finding(run), self.timestamp_finding(run)) if finding]
        checks_held = len(CHECK_NAMES) - len(findings)
        details = {'events': len(run.events), 'spans': len(run.all_spans), 'malformed_log_lines': run.malformed_log_lines,
                   'processes': len(events_by_process(run.events)), 'checks': len(CHECK_NAMES), 'checks_held': checks_held}
        if not findings:
            return self.passed('the run log is complete and consistent (' + counted(len(run.events), 'event') + ', '
                               + counted(len(run.all_spans), 'span') + ')', details=details)
        return self.failed(
            str(len(findings)) + ' of ' + str(len(CHECK_NAMES)) + ' integrity checks did not hold: '
            + '; '.join(finding.message for finding in findings), score=checks_held / len(CHECK_NAMES),
            findings=findings, details=details,
            suggestions=['Open spans and cut-off lines mean the process ended abruptly: find out why it was killed '
                         '(timeout, out of memory, Ctrl-C). Missing starts or parents mean part of the log is gone or '
                         'two logs were mixed: give every run its own run folder.'])

    def malformed_line_finding(self, run):
        if not run.malformed_log_lines:
            return None
        return self.finding(counted(run.malformed_log_lines, 'log line') + ' could not be read as JSON',
                            evidence={'malformed_log_lines': run.malformed_log_lines})

    def unfinished_span_finding(self, run):
        unfinished = unfinished_agent_spans(run)
        if not unfinished:
            return None
        return self.finding(counted(len(unfinished), 'span') + ' started and never finished',
                            evidence=[span_reference(span) for span in unfinished[:EXAMPLES_SHOWN]])

    def finished_without_started_finding(self, run):
        started = {event.span_id for event in run.events if event.event_type == EVENT_STARTED}
        orphans = [event for event in run.events if event.event_type == EVENT_FINISHED and event.span_id not in started]
        if not orphans:
            return None
        return self.finding(counted(len(orphans), 'span') + ' finished without a started event',
                            evidence=[self.event_reference(event) for event in orphans[:EXAMPLES_SHOWN]])

    def unknown_parent_finding(self, run):
        orphans = [event for event in run.events if event.event_type != EVENT_FINISHED and event.parent_span_id
                   and event.parent_span_id not in run.spans_by_id]
        if not orphans:
            return None
        return self.finding(counted(len(orphans), 'event') + ' point at a parent span that is not in the log',
                            evidence=[self.event_reference(event) for event in orphans[:EXAMPLES_SHOWN]])

    def timestamp_finding(self, run):
        unreadable, backwards = [], []
        for events in events_by_process(run.events):
            latest = None
            for event in events:
                moment = parse_timestamp(event.timestamp)
                if moment is None:
                    unreadable.append(event)
                elif latest is not None and moment < latest:
                    backwards.append(event)
                else:
                    latest = moment
        if not unreadable and not backwards:
            return None
        return self.finding(counted(len(backwards), 'event') + ' older than the event before it, '
                            + counted(len(unreadable), 'event') + ' without a readable timestamp',
                            evidence=[self.event_reference(event) for event in (backwards + unreadable)[:EXAMPLES_SHOWN]])

    @staticmethod
    def event_reference(event):
        return {'sequence': event.sequence, 'event_type': event.event_type, 'kind': event.kind, 'name': event.name,
                'timestamp': event.timestamp}
