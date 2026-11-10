"""OptionalStepFailuresEvaluator: which optional stages failed while the run carried on?

Keyword research, on-page and off-page are optional: when one raises, the pipeline records the error and continues, so
the run "succeeds" with part of its output missing. That is the right behaviour for the pipeline and exactly the kind
of quiet degradation an evaluation must make loud.

The same failure is recorded in three places, and a log may hold only some of them, so all three are read and merged
per step:

    run.pipeline_errors            SeoPipelineState.errors: 'keywords: ValueError: message'
    step_error point events        logged by the pipeline when an optional step returns an error
    optional pipeline_step spans   finished with status error
"""

from seo_agents.agent_evaluation.evaluation_domain_models import EvaluationCategory
from seo_agents.agent_evaluation.evaluation_framework.base_evaluator import BaseEvaluator
from seo_agents.agent_evaluation.trajectory_evaluators.evaluator_helpers import (AGENT_PIPELINE_STEP_NAMES,
                                                                                 EVALUATE_STEP_NAME,
                                                                                 NO_PIPELINE_STEPS_REASON,
                                                                                 agent_pipeline_steps,
                                                                                 agent_point_events, counted,
                                                                                 short_text, step_is_optional)
from seo_agents.shared.observability.agent_run_event import OPTIONAL_PIPELINE_STEPS, PIPELINE_STEP_NAMES, PointKind

UNKNOWN_STEP = 'unknown step'
NO_ERROR_TEXT = 'no error text was logged'


class OptionalStepFailuresEvaluator(BaseEvaluator):
    name = 'optional_step_failures'
    category = EvaluationCategory.TRAJECTORY
    description = ('No optional stage (keywords, onpage, offpage) failed and was skipped over: the run did not finish '
                   'with part of its output missing.')

    def not_applicable_reason(self, run):
        if agent_pipeline_steps(run) or self.errors_by_step(run):
            return None
        return NO_PIPELINE_STEPS_REASON

    def evaluate(self, run):
        errors_by_step = self.errors_by_step(run)
        optional_steps = [name for name in AGENT_PIPELINE_STEP_NAMES if name in OPTIONAL_PIPELINE_STEPS]
        details = {'degraded_steps': sorted(errors_by_step), 'optional_steps': optional_steps}
        if not errors_by_step:
            return self.passed('no optional step failed: the run kept every stage of its output', details=details)
        findings = [self.finding('step ' + step + ' failed and the run continued without its output',
                                 evidence={'step': step, 'errors': errors})
                    for step, errors in errors_by_step.items()]
        suggestions = ['Fix the ' + step + ' failure (' + short_text(errors[0], 160) + '); until then every run '
                       'ships without the output of that stage.' for step, errors in errors_by_step.items()]
        return self.failed(
            counted(len(errors_by_step), 'stage') + ' degraded the run: ' + ', '.join(sorted(errors_by_step)),
            score=1.0 - len(errors_by_step) / len(optional_steps), findings=findings, suggestions=suggestions,
            details=details)

    def errors_by_step(self, run):
        """{'keywords': ['ValueError: message', ...]} merged from the three places a failure is recorded."""
        errors = {}
        for text in run.pipeline_errors:
            self.record(errors, self.step_named_in(text), text)
        for event in agent_point_events(run, PointKind.STEP_ERROR):
            self.record(errors, event.name, event.attributes.get('error') or event.message)
        for step in agent_pipeline_steps(run):
            if step.failed and step_is_optional(step):
                self.record(errors, step.name, step.error)
        errors.pop(EVALUATE_STEP_NAME, None)   # a failed evaluation says nothing about the agent
        return errors

    @staticmethod
    def step_named_in(pipeline_error):
        """'keywords' for 'keywords: ValueError: message' (the format of shared.errors.labelled_error)."""
        label = pipeline_error.partition(':')[0].strip()
        return label if label in PIPELINE_STEP_NAMES else UNKNOWN_STEP

    @staticmethod
    def record(errors, step, error_text):
        """Keep each distinct error text once per step; the '<step>: ' label is dropped so the three sources match."""
        text = short_text(error_text or NO_ERROR_TEXT, 400)
        text = text[len(step) + 1:].strip() if text.startswith(step + ':') else text
        recorded = errors.setdefault(step, [])
        if text not in recorded:
            recorded.append(text)
