"""RunDurationBudgetEvaluator: did the run, and every step of it, stay inside its time budget?

    whole run   agent_wall_clock_seconds(run)  vs  SEO_EVAL_MAX_RUN_SECONDS   (default 3600)
    one step    the step span's duration       vs  SEO_EVAL_MAX_STEP_SECONDS  (default 1800)

The score is budget / actual for the worst offender (1.0 when everything is inside its budget), so a run twice over
budget scores 0.5. A step that is over budget comes with its three slowest spans: that is where to look first.
A step without a usable duration (it never finished) is not timed here; PipelineStepCompletionEvaluator reports it.
"""

from seo_agents.agent_evaluation.evaluation_domain_models import SEVERITY_INFO, EvaluationCategory
from seo_agents.agent_evaluation.evaluation_framework.base_evaluator import BaseEvaluator
from seo_agents.agent_evaluation.trajectory_evaluators.evaluator_helpers import (agent_pipeline_steps,
                                                                                 agent_wall_clock_seconds, span_seconds)
from seo_agents.shared.observability.agent_run_event import SpanKind

SPAN_KINDS_INSIDE_A_STEP = (SpanKind.WORKFLOW_NODE, SpanKind.TOOL_CALL, SpanKind.MODEL_CALL, SpanKind.OPERATION)
SLOWEST_SPANS_SHOWN = 3


class RunDurationBudgetEvaluator(BaseEvaluator):
    name = 'run_duration_budget'
    category = EvaluationCategory.COST_AND_LATENCY
    description = ('The whole run finished within SEO_EVAL_MAX_RUN_SECONDS and every pipeline step within '
                   'SEO_EVAL_MAX_STEP_SECONDS.')

    def not_applicable_reason(self, run):
        if agent_wall_clock_seconds(run) is None and not self.timed_steps(run):
            return 'the run log has no usable timestamps and no finished pipeline step to time'
        return None

    def evaluate(self, run):
        run_seconds = agent_wall_clock_seconds(run)
        timed_steps = self.timed_steps(run)
        run_budget, step_budget = self.settings.max_run_seconds, self.settings.max_step_seconds
        findings, suggestions, budget_ratios = [], [], [1.0]
        if run_seconds is not None and run_seconds > run_budget:
            budget_ratios.append(run_budget / run_seconds)
            findings.append(self.finding('the run took ' + self.seconds_text(run_seconds) + ', budget '
                                         + self.seconds_text(run_budget),
                                         evidence={'run_seconds': run_seconds, 'budget_seconds': run_budget}))
            suggestions.append('Shorten the slowest step first, or raise SEO_EVAL_MAX_RUN_SECONDS when this duration is '
                               'expected for a site of this size.')
        for step, seconds in timed_steps:
            if seconds > step_budget:
                budget_ratios.append(step_budget / seconds)
                slowest = self.slowest_spans_inside(run, step.name)
                findings.append(self.finding('step ' + step.name + ' took ' + self.seconds_text(seconds) + ', budget '
                                             + self.seconds_text(step_budget),
                                             evidence={'step': step.name, 'seconds': seconds, 'slowest_spans': slowest}))
                suggestions.append('Step ' + step.name + ' is over budget; its slowest spans are: '
                                   + (', '.join(row['name'] + ' ' + self.seconds_text(row['seconds'])
                                                for row in slowest) or 'not logged') + '.')
        slowest_step = max(timed_steps, key=lambda pair: pair[1], default=None)
        details = {'run_seconds': run_seconds, 'run_budget_seconds': run_budget, 'step_budget_seconds': step_budget,
                   'step_seconds': {step.name: seconds for step, seconds in timed_steps},
                   'slowest_step': slowest_step[0].name if slowest_step else None}
        summary = ('run ' + ('not timed' if run_seconds is None else self.seconds_text(run_seconds))
                   + ' (budget ' + self.seconds_text(run_budget) + ')'
                   + ('' if slowest_step is None else '; slowest step ' + slowest_step[0].name + ' '
                      + self.seconds_text(slowest_step[1]) + ' (budget ' + self.seconds_text(step_budget) + ')'))
        if findings:
            return self.failed('over budget: ' + summary, score=min(budget_ratios), findings=findings,
                               suggestions=suggestions, details=details)
        untimed = [step.name for step in agent_pipeline_steps(run) if span_seconds(step) is None]
        notes = [self.finding('not timed (no duration in the log): ' + ', '.join(untimed), severity=SEVERITY_INFO,
                              evidence={'steps': untimed})] if untimed else []
        return self.passed('within budget: ' + summary, findings=notes, details=details)

    @staticmethod
    def timed_steps(run):
        """[(step span, seconds)] for the steps whose duration is known."""
        return [(step, span_seconds(step)) for step in agent_pipeline_steps(run) if span_seconds(step) is not None]

    @staticmethod
    def slowest_spans_inside(run, stage):
        timed = [(span, span_seconds(span)) for span in run.spans(stage=stage)
                 if span.kind in SPAN_KINDS_INSIDE_A_STEP and span_seconds(span) is not None]
        timed.sort(key=lambda pair: pair[1], reverse=True)
        return [{'kind': span.kind, 'name': span.name, 'seconds': round(seconds, 3)}
                for span, seconds in timed[:SLOWEST_SPANS_SHOWN]]

    @staticmethod
    def seconds_text(seconds):
        return str(round(seconds, 1)) + 's'
