"""ReportOutputEvaluator: what every evaluator of this package has in common.

A report-output evaluator judges the files ONE pipeline step wrote under seo_reports/. Two things are the same for
all of them, so they live here:

    when it applies      not_applicable_reason(): skipped when there is no reports folder, or when the step that
                         writes the folder failed / never ran (the trajectory evaluators report that). A step that
                         reports success with a missing or empty output is NOT skipped: that is a failure.
    how it concludes     verdict(tally, ...): turns a CheckTally (items checked, items that did not hold) into a
                         passed / failed result whose score is the share of items that held. A failed result always
                         carries at least one suggestion: the ones of its findings, then the evaluator's `how_to_fix`.

A subclass sets `pipeline_step`, `output_folder` and `how_to_fix`, and implements evaluate(run).
"""

from seo_agents.agent_evaluation.evaluation_domain_models import EvaluationCategory
from seo_agents.agent_evaluation.evaluation_framework.base_evaluator import BaseEvaluator
from seo_agents.agent_evaluation.report_output_evaluators.report_evaluator_helpers import stage_output_not_evaluable_reason


class ReportOutputEvaluator(BaseEvaluator):
    """Base of the evaluators that read the reports of one pipeline step."""

    category = EvaluationCategory.OUTPUT_QUALITY
    pipeline_step = ''      # the pipeline step whose output this evaluator reads ('explore', 'keywords', ...)
    output_folder = ''      # the folder that step writes under seo_reports/ ('site_model', 'keywords', ...)
    how_to_fix = ''         # where to start looking when this evaluator fails (the last suggestion of a failed result)

    def not_applicable_reason(self, run):
        return stage_output_not_evaluable_reason(run, self.pipeline_step, self.output_folder)

    def verdict(self, tally, *, passed_summary, failed_summary, details=None):
        """passed when every checked item held, else failed; the score is the share of items that held."""
        all_details = {**tally.counts(), **(details or {})}
        if tally.failed:
            needs_how_to_fix = self.how_to_fix and self.how_to_fix not in tally.suggestions
            suggestions = tally.suggestions + ([self.how_to_fix] if needs_how_to_fix else [])
            return self.failed(failed_summary, score=tally.score, findings=tally.findings, suggestions=suggestions,
                               details=all_details)
        return self.passed(passed_summary, score=tally.score, findings=tally.findings, suggestions=tally.suggestions,
                           details=all_details)
