"""Deterministic evaluators that read the REPORTS the run wrote under seo_reports/ (exploration, keywords, on-page,
off-page, bundle).

Plain code, no model: exact, free and repeatable. They catch the runs where every step "succeeded" but the result is
empty, inconsistent, unsafe or wrong. One evaluator class per module, in pipeline order:

    step 3, exploration
        exploration_reports_present_evaluator.py          the files later stages read exist, parse, list pages
        exploration_page_coverage_evaluator.py            page fields, duplicate URLs, attribution, the 17 collectors
    step 4, keyword research
        keyword_report_integrity_evaluator.py             keyword_map.json / CSV / audits keep their contract
        keyword_cannibalization_evaluator.py              no keyword targets two pages
        keyword_degraded_mode_evaluator.py                ran with a data provider and the Jev judge
    step 5, on-page + technical proposals
        onpage_report_integrity_evaluator.py              folder complete, proposals well formed, no duplicates
        onpage_check_completion_evaluator.py              how many of the 21 checks finished per page
        onpage_proposal_constraints_evaluator.py          title / description / H1 / canonical / JSON-LD / placeholders
    step 6, off-page
        offpage_safety_gate_evaluator.py                  SAFETY: nothing approved or sent by the pipeline
        offpage_report_integrity_evaluator.py             opportunities deduplicated, in range, backed by evidence
    step 7, bundle
        report_bundle_integrity_evaluator.py              the bundle lists what exists, loses nothing, has clean names
    the whole run
        report_secret_and_path_leak_scan_evaluator.py     SAFETY: no credential, no machine-local path is published
        cross_stage_consistency_evaluator.py              the stages describe the same pages and the same site

    base_report_output_evaluator.py    ReportOutputEvaluator: when a stage's output is judged, and the verdict
    report_file_locations.py           file names, statuses and limits repeated from the stages (with their source)
    report_evaluator_helpers.py        safe readers, shape helpers and CheckTally (items checked / items that held)
    report_content_readers.py          readers for the report parts several evaluators need
    local_path_patterns.py             what a machine-local absolute path looks like

REPORT_OUTPUT_EVALUATOR_CLASSES lists every evaluator class of this package in run order; EvaluatorFactory reads it.
To add an evaluator: write the class in its own module (see base_report_output_evaluator.py) and add it here.
"""

from seo_agents.agent_evaluation.report_output_evaluators.cross_stage_consistency_evaluator import (
    CrossStageConsistencyEvaluator)
from seo_agents.agent_evaluation.report_output_evaluators.exploration_page_coverage_evaluator import (
    ExplorationPageCoverageEvaluator)
from seo_agents.agent_evaluation.report_output_evaluators.exploration_reports_present_evaluator import (
    ExplorationReportsPresentEvaluator)
from seo_agents.agent_evaluation.report_output_evaluators.keyword_cannibalization_evaluator import (
    KeywordCannibalizationEvaluator)
from seo_agents.agent_evaluation.report_output_evaluators.keyword_degraded_mode_evaluator import (
    KeywordDegradedModeEvaluator)
from seo_agents.agent_evaluation.report_output_evaluators.keyword_report_integrity_evaluator import (
    KeywordReportIntegrityEvaluator)
from seo_agents.agent_evaluation.report_output_evaluators.offpage_report_integrity_evaluator import (
    OffpageReportIntegrityEvaluator)
from seo_agents.agent_evaluation.report_output_evaluators.offpage_safety_gate_evaluator import OffpageSafetyGateEvaluator
from seo_agents.agent_evaluation.report_output_evaluators.onpage_check_completion_evaluator import (
    OnpageCheckCompletionEvaluator)
from seo_agents.agent_evaluation.report_output_evaluators.onpage_proposal_constraints_evaluator import (
    OnpageProposalConstraintsEvaluator)
from seo_agents.agent_evaluation.report_output_evaluators.onpage_report_integrity_evaluator import (
    OnpageReportIntegrityEvaluator)
from seo_agents.agent_evaluation.report_output_evaluators.report_bundle_integrity_evaluator import (
    ReportBundleIntegrityEvaluator)
from seo_agents.agent_evaluation.report_output_evaluators.report_secret_and_path_leak_scan_evaluator import (
    ReportSecretAndPathLeakScanEvaluator)

REPORT_OUTPUT_EVALUATOR_CLASSES = (
    ExplorationReportsPresentEvaluator,
    ExplorationPageCoverageEvaluator,
    KeywordReportIntegrityEvaluator,
    KeywordCannibalizationEvaluator,
    KeywordDegradedModeEvaluator,
    OnpageReportIntegrityEvaluator,
    OnpageCheckCompletionEvaluator,
    OnpageProposalConstraintsEvaluator,
    OffpageSafetyGateEvaluator,
    OffpageReportIntegrityEvaluator,
    ReportBundleIntegrityEvaluator,
    ReportSecretAndPathLeakScanEvaluator,
    CrossStageConsistencyEvaluator,
)
