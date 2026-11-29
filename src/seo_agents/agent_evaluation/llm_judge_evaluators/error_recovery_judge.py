"""ErrorRecoveryJudge: when something failed, did the agent recover well?

Failures are normal for an agent (a website times out, a model answers in the wrong shape). What matters is the
reaction: a retry that succeeded, a fallback, an honest "this part is missing" in the output - or a swallowed error,
the same failing call repeated unchanged, a step that reported success without its data. Counting failures is a
deterministic evaluator's job; judging the REACTION needs a reader.

Evidence (rubric 'error-recovery'):
    failure_totals    how many spans failed / never finished, how many answers were rejected, provider errors,
                      and how many distinct failures exist versus how many are shown
    pipeline_steps    [{'name', 'status'}]: how each step ended
    pipeline_errors   the errors the pipeline recorded for optional steps that failed
    samples           incidents (failure_incident_collector.py): the failure, the spans around it, the events
                      before and after, whether the same call was tried again

Skipped when the run had no failure at all (nothing to recover from).
"""

from seo_agents.agent_evaluation.evaluation_domain_models import EvaluationCategory
from seo_agents.agent_evaluation.llm_judge.graded_run_activity import GradedRunActivity
from seo_agents.agent_evaluation.llm_judge_evaluators.base_llm_judge_evaluator import BaseLlmJudgeEvaluator
from seo_agents.agent_evaluation.llm_judge_evaluators.evidence_sampling import evenly_spread_sample, shorten_text
from seo_agents.agent_evaluation.llm_judge_evaluators.failure_incident_collector import FailureIncidentCollector
from seo_agents.shared.observability.agent_run_event import SpanKind

PIPELINE_ERROR_CHARS = 240
PIPELINE_ERRORS_SHOWN = 8


class ErrorRecoveryJudge(BaseLlmJudgeEvaluator):
    name = 'error_recovery_judge'
    rubric_name = 'error-recovery'
    category = EvaluationCategory.TRAJECTORY
    stage = 'pipeline'
    description = 'When a tool, a model call or a step failed, did the agent retry, fall back or report it honestly?'

    def __init__(self, judge=None, settings=None, incident_collector=None):
        super().__init__(judge, settings)
        self.incident_collector = incident_collector or FailureIncidentCollector()

    def evidence_missing_reason(self, run):
        totals = self.incident_collector.failure_totals(run)
        if any(totals.values()):
            return None
        return 'the run had no failed or unfinished spans, rejected answers or provider errors: nothing to recover from'

    def collect_evidence(self, run):
        incidents = self.incident_collector.incidents(run)
        if not incidents:
            return None
        shown = evenly_spread_sample(incidents, self.sample_size())
        totals = {**self.incident_collector.failure_totals(run), 'distinct_failures': len(incidents),
                  'distinct_failures_shown': len(shown)}
        steps = [{'name': step.name, 'status': step.status}
                 for step in GradedRunActivity(run).spans(kind=SpanKind.PIPELINE_STEP)]
        errors = [shorten_text(error, PIPELINE_ERROR_CHARS) for error in run.pipeline_errors[:PIPELINE_ERRORS_SHOWN]]
        return {'failure_totals': totals, 'pipeline_steps': steps, 'pipeline_errors': errors, 'samples': shown}
