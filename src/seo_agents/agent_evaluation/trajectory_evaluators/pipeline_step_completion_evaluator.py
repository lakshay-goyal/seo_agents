"""PipelineStepCompletionEvaluator: did the run get from 'clone' to 'bundle'?

The first question about any agent run: did it reach the end. Each of the seven pipeline steps is looked up in the
log and put in one of four states:

    completed        the step finished with status ok (or skipped: it decided there was nothing to do)
    failed           the step finished with status error
    never finished   the step started and the log ends before it finished (the process was killed or hung)
    never started    no span for the step (an earlier step stopped the run)

A required step (clone, install, explore, bundle) weighs 1.0 in the score and a problem with it is critical; an
optional step (keywords, onpage, offpage) weighs 0.5, because the run is designed to continue without it.
"""

from seo_agents.agent_evaluation.evaluation_domain_models import SEVERITY_CRITICAL, SEVERITY_WARNING, EvaluationCategory
from seo_agents.agent_evaluation.evaluation_framework.base_evaluator import BaseEvaluator
from seo_agents.agent_evaluation.trajectory_evaluators.evaluator_helpers import (AGENT_PIPELINE_STEP_NAMES,
                                                                                 NO_PIPELINE_STEPS_REASON,
                                                                                 agent_pipeline_steps, counted,
                                                                                 short_text)
from seo_agents.shared.observability.agent_run_event import OPTIONAL_PIPELINE_STEPS, STATUS_ERROR

STEP_COMPLETED = 'completed'
STEP_FAILED = 'failed'
STEP_NEVER_FINISHED = 'never finished'
STEP_NEVER_STARTED = 'never started'

REQUIRED_STEP_WEIGHT = 1.0
OPTIONAL_STEP_WEIGHT = 0.5

SUGGESTION_BY_STATE = {
    STEP_FAILED: 'Read the `error` of the failed pipeline_step span in agent_run_log.jsonl and fix its cause; then '
                 'look at the failed workflow nodes and tool calls of that stage for where it began.',
    STEP_NEVER_FINISHED: 'A step that never finished means the process was killed or hung inside it: the last events '
                         'of that stage in agent_run_log.jsonl show the span that was still open.',
    STEP_NEVER_STARTED: 'Steps that never started are a consequence: fix the earlier step that stopped the run.',
}


class PipelineStepCompletionEvaluator(BaseEvaluator):
    name = 'pipeline_step_completion'
    category = EvaluationCategory.TRAJECTORY
    description = ('Every pipeline step from clone to bundle started and finished without an error; a required step '
                   'weighs twice as much as an optional one.')

    def not_applicable_reason(self, run):
        return None if agent_pipeline_steps(run) else NO_PIPELINE_STEPS_REASON

    def evaluate(self, run):
        states = {name: self.state_of(run.pipeline_step(name)) for name in AGENT_PIPELINE_STEP_NAMES}
        problems = {name: state for name, state in states.items() if state != STEP_COMPLETED}
        earned = sum(self.weight_of(name) for name in states if name not in problems)
        score = earned / sum(self.weight_of(name) for name in states)
        details = {'step_states': states, 'steps_expected': len(states), 'steps_completed': len(states) - len(problems)}
        if not problems:
            return self.passed('all ' + counted(len(states), 'pipeline step') + ' finished without an error',
                               details=details)
        summary = (str(len(problems)) + ' of ' + counted(len(states), 'pipeline step') + ' did not complete: '
                   + ', '.join(name + ' (' + state + ')' for name, state in problems.items()))
        findings = [self.finding_for(name, state, run.pipeline_step(name)) for name, state in problems.items()]
        suggestions = [text for state, text in SUGGESTION_BY_STATE.items() if state in problems.values()]
        return self.failed(summary, score=score, findings=findings, suggestions=suggestions, details=details)

    @staticmethod
    def state_of(step):
        if step is None:
            return STEP_NEVER_STARTED
        if not step.finished:
            return STEP_NEVER_FINISHED
        return STEP_FAILED if step.status == STATUS_ERROR else STEP_COMPLETED

    @staticmethod
    def weight_of(step_name):
        return OPTIONAL_STEP_WEIGHT if step_name in OPTIONAL_PIPELINE_STEPS else REQUIRED_STEP_WEIGHT

    def finding_for(self, step_name, state, step):
        optional = step_name in OPTIONAL_PIPELINE_STEPS
        evidence = {'step': step_name, 'state': state, 'optional': optional}
        if step is not None and step.error:
            evidence['error'] = short_text(step.error, 300)
        return self.finding(('optional' if optional else 'required') + ' step ' + step_name + ' ' + state,
                            severity=SEVERITY_WARNING if optional else SEVERITY_CRITICAL, evidence=evidence)
