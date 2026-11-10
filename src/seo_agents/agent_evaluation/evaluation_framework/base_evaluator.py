"""BaseEvaluator: the shape of every evaluator (Template Method pattern).

An evaluator answers ONE question about ONE run ("did every pipeline step finish?", "are the accepted keywords
relevant to their page?"). To add one:

    class StepCompletionEvaluator(BaseEvaluator):
        name = 'pipeline_step_completion'            # unique; also the Langfuse score name
        category = EvaluationCategory.TRAJECTORY
        stage = 'pipeline'                           # or the pipeline step it looks at
        description = 'Every pipeline step started and finished, in order.'

        def not_applicable_reason(self, run):        # optional
            return 'the run log has no pipeline steps' if not run.pipeline_steps() else None

        def evaluate(self, run):                     # required
            missing = [...]
            if missing:
                return self.failed('2 of 7 steps never finished', score=5 / 7,
                                   findings=[self.finding('step keywords never finished', evidence='keywords')],
                                   suggestions=['...'])
            return self.passed('all 7 steps finished in order')

then register the class with one line in the tuple of its package (TRAJECTORY_EVALUATOR_CLASSES in
trajectory_evaluators/__init__.py, and the same for report_output_evaluators/ and llm_judge_evaluators/).
EvaluatorFactory builds whatever those tuples hold.

The caller (EvaluationRunner) always goes through evaluate_safely(run): it asks not_applicable_reason() first (-> skipped), then
calls evaluate(), and turns an exception inside evaluate() into an `error` result. So an evaluator can simply raise
when something is truly unexpected, and it never has to build an EvaluationResult by hand: passed() / failed() /
skipped() / scored() fill in the name, category, method and stage.
"""

from seo_agents.agent_evaluation.evaluation_domain_models import (METHOD_DETERMINISTIC, OUTCOME_ERROR, OUTCOME_FAILED,
                                                                  OUTCOME_PASSED, OUTCOME_SKIPPED, SEVERITY_WARNING,
                                                                  EvaluationFinding, EvaluationResult)
from seo_agents.agent_evaluation.evaluation_settings import EvaluationSettings
from seo_agents.shared.errors.error_reporting import describe_error


class BaseEvaluator:
    """One question about one run. Subclasses set the class attributes and implement evaluate(run)."""

    name = ''                       # unique snake_case id (report key, Langfuse score name)
    category = ''                   # an EvaluationCategory value
    stage = 'pipeline'              # 'pipeline', or the pipeline step this evaluator judges
    method = METHOD_DETERMINISTIC   # METHOD_LLM_JUDGE for judge evaluators
    description = ''                # one sentence: the question this evaluator answers
    pass_threshold = 1.0            # scored(): a score at or above this is `passed`

    def __init__(self, settings=None):
        """settings: the budgets and switches (EvaluationSettings); read from the environment when omitted."""
        self.settings = settings or EvaluationSettings.from_environment()

    # ------------------------------------------------------------------ what a subclass implements
    def not_applicable_reason(self, run):
        """Why this evaluator has nothing to judge in `run` (it is then `skipped`), or None when it applies."""
        return None

    def evaluate(self, run):
        """Judge `run` (an AgentRunRecord) and return an EvaluationResult built with passed() / failed() / scored()."""
        raise NotImplementedError

    # ------------------------------------------------------------------ what the runner calls
    def evaluate_safely(self, run):
        """skipped when not applicable; else evaluate(); an exception becomes an `error` result (never raised)."""
        try:
            reason = self.not_applicable_reason(run)
            if reason:
                return self.skipped(reason)
            result = self.evaluate(run)
        except Exception as error:  # noqa: BLE001 - a broken evaluator must not stop the other evaluators
            return self.errored(describe_error(error, 300))
        if not isinstance(result, EvaluationResult):
            return self.errored('evaluate() returned ' + type(result).__name__ + ' instead of an EvaluationResult')
        return result

    # ------------------------------------------------------------------ result builders
    def result(self, outcome, summary, *, score=None, findings=None, suggestions=None, details=None, judge=None):
        return EvaluationResult(evaluator=self.name, category=self.category, method=self.method, stage=self.stage,
                                outcome=outcome, score=None if score is None else round(min(1.0, max(0.0, score)), 3),
                                summary=summary, findings=list(findings or []), suggestions=list(suggestions or []),
                                details=dict(details or {}), judge=judge)

    def passed(self, summary, *, score=1.0, findings=None, suggestions=None, details=None, judge=None):
        return self.result(OUTCOME_PASSED, summary, score=score, findings=findings, suggestions=suggestions,
                           details=details, judge=judge)

    def failed(self, summary, *, score=0.0, findings=None, suggestions=None, details=None, judge=None):
        return self.result(OUTCOME_FAILED, summary, score=score, findings=findings, suggestions=suggestions,
                           details=details, judge=judge)

    def scored(self, score, summary, *, findings=None, suggestions=None, details=None, judge=None):
        """passed when score >= pass_threshold, else failed (for evaluators that measure a ratio)."""
        outcome = OUTCOME_PASSED if score >= self.pass_threshold else OUTCOME_FAILED
        return self.result(outcome, summary, score=score, findings=findings, suggestions=suggestions, details=details,
                           judge=judge)

    def skipped(self, reason):
        return self.result(OUTCOME_SKIPPED, reason)

    def errored(self, error_text):
        return self.result(OUTCOME_ERROR, 'evaluator crashed: ' + error_text)

    @staticmethod
    def finding(message, *, severity=SEVERITY_WARNING, evidence=None, suggestion=None):
        return EvaluationFinding(message=message, severity=severity, evidence=evidence, suggestion=suggestion)
