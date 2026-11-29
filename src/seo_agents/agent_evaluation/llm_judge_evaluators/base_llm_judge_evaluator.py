"""BaseLlmJudgeEvaluator: the shape of every evaluator that asks the LLM judge (Template Method pattern).

A judge evaluator does three things, and a subclass writes only the first:

    1. collect EVIDENCE      pick a small, deterministic sample of what the run did or wrote (collect_evidence)
    2. ask the JUDGE         judge.judge(rubric_name, evidence) -> JudgeVerdict           (done here)
    3. report the RESULT     verdict -> EvaluationResult: passed / failed, score, findings (done here)

To add one:

    class KeywordRelevanceJudge(BaseLlmJudgeEvaluator):
        name = 'keyword_relevance_judge'
        rubric_name = 'keyword-relevance'            # shared/config/prompts/evals/keyword-relevance/SKILL.md
        category = EvaluationCategory.OUTPUT_QUALITY
        stage = 'keywords'
        description = 'Are the accepted keywords relevant to their page?'

        def evidence_missing_reason(self, run):      # optional: a precise reason for `skipped`
            return None if run.report_exists('keywords/keyword_map.json') else 'keyword_map.json was not written'

        def collect_evidence(self, run):             # required: a JSON-able dict, or None when there is nothing
            return {'samples': [...]}

then write the rubric file and add the class to LLM_JUDGE_EVALUATOR_CLASSES (__init__.py).

Outcomes (a judge problem is never reported as an agent failure):
    skipped   the judge is switched off / has no API key / the provider is down, or there is no evidence to grade
    error     the judge answered but no answer was usable (JudgeAnswerError; BaseEvaluator.evaluate_safely reports it)
    passed    rating >= EvaluationSettings.judge_pass_score
    failed    rating below it; the judge's `issues` become the findings, its `suggestions` the suggestions

    BaseLlmJudgeEvaluator(judge=None, settings=None)
    first_sentence(text)      the summary line of a result: the first sentence of the judge's reasoning
"""

import re

from seo_agents.agent_evaluation.evaluation_domain_models import METHOD_LLM_JUDGE, SEVERITY_INFO, SEVERITY_WARNING
from seo_agents.agent_evaluation.evaluation_framework.base_evaluator import BaseEvaluator
from seo_agents.agent_evaluation.llm_judge.llm_judge import JudgeUnavailableError, LlmJudge

SUMMARY_CHARS = 240
SENTENCE_END = re.compile(r'(?<=[.!?])\s')
SMALLEST_SAMPLE_CHARS = 400
EVIDENCE_SHARE_FOR_SAMPLES = 0.8     # the rest of the budget is for the facts around the samples


def first_sentence(text):
    """The first sentence of `text`, at most SUMMARY_CHARS characters."""
    sentence = SENTENCE_END.split(' '.join(text.split()), maxsplit=1)[0]
    return sentence if len(sentence) <= SUMMARY_CHARS else sentence[:SUMMARY_CHARS - 3] + '...'


class BaseLlmJudgeEvaluator(BaseEvaluator):
    """One question, answered by the LLM judge. Subclasses set `rubric_name` and implement collect_evidence(run)."""

    method = METHOD_LLM_JUDGE
    rubric_name = ''                  # the rubric folder under shared/config/prompts/evals/
    evidence_items_key = 'samples'    # the evidence key that holds the sampled items (counted in the result)

    def __init__(self, judge=None, settings=None):
        """judge: the shared LlmJudge (built from the settings when omitted; tests pass a judge with a fake model)."""
        super().__init__(settings)
        self.judge = judge or LlmJudge(self.settings)

    # ------------------------------------------------------------------ what a subclass implements
    def evidence_missing_reason(self, run):
        """Why there is nothing for the judge to read in `run` (-> skipped), or None."""
        return None

    def collect_evidence(self, run):
        """The JSON-able evidence dict for the judge, or None when the run holds nothing to grade."""
        raise NotImplementedError

    # ------------------------------------------------------------------ the template
    def not_applicable_reason(self, run):
        """The judge's own reason first (no key, switched off), then the missing evidence."""
        judge_reason = self.judge.unavailable_reason()
        if judge_reason:
            return 'LLM judge not available: ' + judge_reason
        return self.evidence_missing_reason(run)

    def evaluate(self, run):
        evidence = self.collect_evidence(run)
        if not evidence:
            return self.skipped('no evidence to grade for rubric ' + self.rubric_name)
        try:
            verdict = self.judge.judge(self.rubric_name, evidence)
        except JudgeUnavailableError as error:
            return self.skipped('LLM judge not available: ' + str(error))
        return self.result_from_verdict(verdict, evidence)

    def result_from_verdict(self, verdict, evidence):
        """JudgeVerdict -> EvaluationResult. The judge's issues are findings; on a passed result they are only notes."""
        severity = SEVERITY_INFO if verdict.passed else SEVERITY_WARNING
        findings = [self.finding(issue, severity=severity, evidence='judge rubric ' + verdict.rubric)
                    for issue in verdict.issues]
        evidence_items = self.evidence_item_count(evidence)
        judge = {'model': verdict.model, 'rubric': verdict.rubric, 'rating': verdict.rating,
                 'reasoning': verdict.reasoning, 'attempts': verdict.attempts, 'evidence_items': evidence_items}
        details = {'rating': verdict.rating, 'pass_rating': self.settings.judge_pass_score,
                   'evidence_items': evidence_items}
        build_result = self.passed if verdict.passed else self.failed
        return build_result(first_sentence(verdict.reasoning), score=verdict.score, findings=findings,
                            suggestions=verdict.suggestions, details=details, judge=judge)

    def evidence_item_count(self, evidence):
        """How many sampled items the judge saw (1 when the evidence is one document, such as a timeline)."""
        items = evidence.get(self.evidence_items_key)
        return len(items) if isinstance(items, list) else 1

    # ------------------------------------------------------------------ helpers for subclasses
    def sample_size(self):
        return self.settings.judge_sample_size

    @staticmethod
    def report_unavailable_reason(run, relative_path):
        """The skip reason for a report that run.read_report_json() could not give us."""
        why = run.report_read_errors.get(relative_path, 'empty or not a JSON object')
        return 'seo_reports/' + relative_path + ' is not available (' + why + ')'

    def chars_per_sample(self):
        """How much text one sampled item may use so that a full sample still fits in the judge's evidence cap."""
        share = int(self.settings.judge_evidence_chars * EVIDENCE_SHARE_FOR_SAMPLES) // max(1, self.sample_size())
        return max(SMALLEST_SAMPLE_CHARS, share)
