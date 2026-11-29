"""EvaluationRunner: run a list of evaluators on one run, one after the other, and collect their results.

For each evaluator the runner
    1. opens an `evaluation` span in the agent run log (so the evaluation itself is visible in the log and in
       Langfuse, and the terminal shows 'EVAL  < pipeline_step_completion passed score=1.0'),
    2. calls evaluator.evaluate_safely(run_record),
    3. stores how long it took in result.duration_seconds.

One evaluator can never stop the others. evaluate_safely() already turns an exception inside evaluate() into an
`error` result; the runner adds a second guard for an evaluator that is broken in another way (evaluate_safely
overridden and raising, or returning something that is not an EvaluationResult).

    EvaluationRunner().run(evaluators, run_record)   -> [EvaluationResult, ...] in the same order
"""

import time

from seo_agents.agent_evaluation.evaluation_domain_models import METHOD_DETERMINISTIC, OUTCOME_ERROR, EvaluationResult
from seo_agents.shared.errors.error_reporting import describe_error
from seo_agents.shared.observability.agent_run_event import SpanKind
from seo_agents.shared.observability.agent_run_logger import get_agent_run_logger

ERROR_TEXT_LIMIT = 300


class EvaluationRunner:
    """Runs evaluators and logs each one as a span."""

    def __init__(self, logger=None):
        """logger: the AgentRunLogger to log the evaluation spans to (default: the logger of the run in progress,
        which is a no-op outside a run, e.g. when a run folder is evaluated from the command line)."""
        self.logger = logger

    def run(self, evaluators, run_record):
        return [self.run_one(evaluator, run_record) for evaluator in evaluators]

    def run_one(self, evaluator, run_record):
        logger = self.logger or get_agent_run_logger()
        evaluator_name = str(getattr(evaluator, 'name', '') or type(evaluator).__name__)
        begun = time.perf_counter()
        with logger.span(SpanKind.EVALUATION, evaluator_name) as span:
            result = self.result_of(evaluator, evaluator_name, run_record)
            span.add_attributes(outcome=result.outcome, score=result.score, method=result.method)
            span.set_output({'summary': result.summary})
        result.duration_seconds = round(time.perf_counter() - begun, 3)
        return result

    def result_of(self, evaluator, evaluator_name, run_record):
        """evaluator.evaluate_safely(run_record), or an `error` result when even that fails."""
        try:
            result = evaluator.evaluate_safely(run_record)
        except Exception as error:  # noqa: BLE001 - a broken evaluator must not stop the other evaluators
            return self.error_result(evaluator, evaluator_name, describe_error(error, ERROR_TEXT_LIMIT))
        if not isinstance(result, EvaluationResult):
            return self.error_result(evaluator, evaluator_name, 'evaluate_safely() returned ' + type(result).__name__
                                     + ' instead of an EvaluationResult')
        return result

    @staticmethod
    def error_result(evaluator, evaluator_name, error_text):
        """Built by hand, because the evaluator's own result builders cannot be trusted at this point."""
        return EvaluationResult(evaluator=evaluator_name, category=str(getattr(evaluator, 'category', '')),
                                method=str(getattr(evaluator, 'method', METHOD_DETERMINISTIC)),
                                stage=str(getattr(evaluator, 'stage', 'pipeline')), outcome=OUTCOME_ERROR,
                                summary='evaluator crashed: ' + error_text)
