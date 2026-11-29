"""AgentPerformanceAdvisor: "how is my agent performing, could it be better, what should I change?"

Each evaluator answers one narrow question. The advisor is the last step: ONE model call that reads everything the
evaluation produced and writes the improvement plan a person acts on.

    evidence it receives
        run_facts              the numbers of the run (run_facts_collector.py)
        outcome_counts         how many evaluators passed / failed / were skipped / crashed
        evaluation_results     every evaluator result: name, outcome, score, summary, top findings, suggestions
        timeline               the condensed run log (run_timeline_formatter.py), sized to what is left of the budget

    the plan it returns (improvement_plan_validation.py checks the shape, with the usual repair turn)
        overall_assessment, performance_rating 1..5, strengths, weaknesses,
        prioritized_improvements [{title, why, how, expected_impact, priority}], needs_human_review,
        judge {model, rubric, attempts}

The advisor is a judge call like any other (rubric 'improvement-advisor', label 'evals:improvement-advisor'), so it
shares the judge's switch, model tier, evidence cap and prompt-injection rules. It never raises: when the judge is
unavailable, gives no usable plan or anything else goes wrong, advise() returns None and the reason is logged once
(and kept in `last_failure_reason`); the evaluation report is then written without a plan.

    AgentPerformanceAdvisor(judge=None, settings=None)    unavailable_reason(), advise(run, results) -> dict | None
"""

import json

from seo_agents.agent_evaluation.evaluation_domain_models import OUTCOMES, OUTCOME_PASSED
from seo_agents.agent_evaluation.evaluation_settings import EvaluationSettings
from seo_agents.agent_evaluation.llm_judge.improvement_plan_validation import validate_improvement_plan
from seo_agents.agent_evaluation.llm_judge.llm_judge import LlmJudge
from seo_agents.agent_evaluation.llm_judge.run_facts_collector import RunFactsCollector
from seo_agents.agent_evaluation.llm_judge.run_timeline_formatter import RunTimelineFormatter
from seo_agents.shared.errors.error_reporting import describe_error
from seo_agents.shared.workflow_support.step_logger import log

ADVISOR_RUBRIC = 'improvement-advisor'
SUMMARY_CHARS = 300
FINDING_CHARS = 240
FINDINGS_PER_RESULT = 4
SUGGESTIONS_PER_RESULT = 3
SMALLEST_TIMELINE_CHARS = 2000
PACKET_OVERHEAD_CHARS = 600     # room for the packet's own keys and notices around the evidence
FAILURE_REASON_CHARS = 300


class AgentPerformanceAdvisor:
    """Turns the evaluator results of one run into an improvement plan."""

    def __init__(self, judge=None, settings=None, facts_collector=None):
        self.settings = settings or EvaluationSettings.from_environment()
        self.judge = judge or LlmJudge(self.settings)
        self.facts_collector = facts_collector or RunFactsCollector()
        self.last_failure_reason = None     # why the last advise() returned None

    def unavailable_reason(self):
        """Why no plan can be written (the judge's reason), or None."""
        return self.judge.unavailable_reason()

    def advise(self, run, results):
        """run: AgentRunRecord; results: the EvaluationResult list of the run -> the plan dict, or None."""
        self.last_failure_reason = self.unavailable_reason()
        if self.last_failure_reason:
            return None
        try:
            reply = self.judge.answer(ADVISOR_RUBRIC, self.evidence(run, results), validate_improvement_plan)
        except Exception as error:  # noqa: BLE001 - a missing plan must never stop the evaluation report
            self.last_failure_reason = describe_error(error, FAILURE_REASON_CHARS)
            log('improvement advisor: no plan written (' + self.last_failure_reason + ')')
            return None
        return {**reply.answer, 'judge': {'model': reply.model, 'rubric': ADVISOR_RUBRIC, 'attempts': reply.attempts}}

    # ------------------------------------------------------------------ evidence
    def evidence(self, run, results):
        """The packet for the advisor; the timeline comes last and gets whatever the budget has left."""
        evidence = {'run_facts': self.facts_collector.collect(run),
                    'outcome_counts': self.outcome_counts(results),
                    'evaluation_results': [self.result_row(result) for result in results]}
        used = len(json.dumps(evidence, ensure_ascii=False, default=str)) + PACKET_OVERHEAD_CHARS
        timeline_chars = max(SMALLEST_TIMELINE_CHARS, self.settings.judge_evidence_chars - used)
        evidence['timeline'] = RunTimelineFormatter(timeline_chars).format(run)
        return evidence

    @staticmethod
    def outcome_counts(results):
        return {outcome: sum(1 for result in results if result.outcome == outcome) for outcome in OUTCOMES}

    @staticmethod
    def result_row(result):
        """One evaluator result, short. A passed result keeps only its headline: the plan is about what to change."""
        row = {'evaluator': result.evaluator, 'category': result.category, 'method': result.method,
               'stage': result.stage, 'outcome': result.outcome, 'score': result.score,
               'summary': result.summary[:SUMMARY_CHARS]}
        if result.outcome == OUTCOME_PASSED and not result.findings:
            return row
        row['findings'] = [str(finding.message)[:FINDING_CHARS] for finding in result.findings[:FINDINGS_PER_RESULT]]
        row['suggestions'] = [str(suggestion)[:FINDING_CHARS] for suggestion in result.suggestions[:SUGGESTIONS_PER_RESULT]]
        return row
