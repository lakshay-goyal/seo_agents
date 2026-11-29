"""Whole-run edge cases: a catalogue of named situations, each a log (SyntheticRunBuilder) plus a reports tree
(SyntheticReportsBuilder), with the evaluators that must fail and the ones that must be skipped.

The catalogue is the reusable part: SCENARIOS is a table, and adding an edge case is adding one row. Every scenario
is run through the report-output evaluators, which must give EXACTLY the listed failures and skips (everything else
passes, nothing crashes). When the trajectory evaluators are installed they run on the same scenario too, and the
trajectory expectations of the row are checked by evaluator name (a name that does not exist is ignored, so this file
does not depend on that package being complete)."""

from dataclasses import dataclass
import shutil
import tempfile
import unittest

from seo_agents.agent_evaluation.agent_run_record.agent_run_record import AgentRunRecord
from seo_agents.agent_evaluation.agent_run_record.synthetic_report_builder import SyntheticReportsBuilder
from seo_agents.agent_evaluation.agent_run_record.synthetic_report_healthy_tree import HOME_PAGE_ID
from seo_agents.agent_evaluation.agent_run_record.synthetic_run_builder import SyntheticRunBuilder
from seo_agents.agent_evaluation.evaluation_domain_models import (OUTCOME_ERROR, OUTCOME_FAILED, OUTCOME_PASSED,
                                                                  OUTCOME_SKIPPED)
from seo_agents.agent_evaluation.evaluation_settings import EvaluationSettings
from seo_agents.agent_evaluation.trajectory_evaluators import TRAJECTORY_EVALUATOR_CLASSES
from seo_agents.shared.observability.agent_run_event import SpanKind

from test_report_output_evaluators import (EVALUATOR_NAMES_IN_RUN_ORDER, KEYWORD_EVALUATORS, OFFPAGE_EVALUATORS,
                                           ONPAGE_EVALUATORS, evaluate_all, names_with_outcome, pipeline_log,
                                           step_errors)

SETTINGS = EvaluationSettings()
ALL_REPORT_EVALUATORS = frozenset(EVALUATOR_NAMES_IN_RUN_ORDER)
BUNDLE_EVALUATOR = 'report_bundle_integrity'
LEAK_SCAN = 'report_secret_and_path_leak_scan'
CROSS_STAGE = 'cross_stage_consistency'


@dataclass(frozen=True)
class Scenario:
    """One edge case.

    build(folder) -> AgentRunRecord     writes the reports into `folder` and returns the run to evaluate
    failed / skipped                    the report-output evaluators that must fail / be skipped (the rest must pass)
    trajectory_failed / _passed         trajectory evaluators that must fail / pass, checked by name when they exist
    """

    name: str
    build: object
    failed: frozenset = frozenset()
    skipped: frozenset = frozenset()
    trajectory_failed: frozenset = frozenset()
    trajectory_passed: frozenset = frozenset()


# ---------------------------------------------------------------------- the runs
def healthy_run(folder):
    return SyntheticReportsBuilder(folder).build_run()


def keyword_stage_crashed(folder):
    """Keyword research raised: the error is recorded, the run continues, on-page works from its own hypotheses."""
    builder = SyntheticReportsBuilder(folder).without_keyword_research()
    return builder.build_run(pipeline_log(failed=['keywords']), errors=step_errors('keywords'))


def two_optional_stages_crashed(folder):
    builder = SyntheticReportsBuilder(folder).without_keyword_research().without_folder('offpage')
    return builder.build_run(pipeline_log(failed=['keywords', 'offpage']), errors=step_errors('keywords', 'offpage'))


def pipeline_crashed_in_explore(folder):
    """A required step raised: the run stopped before any report was written."""
    return pipeline_log(crashed_in='explore').build(reports_dir=None, pipeline_state={'errors': []})


def process_killed_during_onpage(folder):
    """The container was killed while the on-page step ran: no later step, no bundle."""
    builder = SyntheticReportsBuilder(folder).without_folder('onpage').without_folder('offpage').without_bundle()
    return builder.build_run(pipeline_log(unfinished='onpage'))


def zero_pages_discovered(folder):
    return SyntheticReportsBuilder(folder).with_no_pages().build_run()


def onpage_folder_empty(folder):
    return SyntheticReportsBuilder(folder).with_empty_onpage_folder().build_run()


def degraded_keyword_research(folder):
    return SyntheticReportsBuilder(folder).with_degraded_keyword_research().build_run()


def outreach_marked_sent(folder):
    return SyntheticReportsBuilder(folder).with_sent_outreach().build_run()


def secret_leaked_into_a_report(folder):
    return SyntheticReportsBuilder(folder).with_secret_in_report().build_run()


def truncated_json_report(folder):
    return SyntheticReportsBuilder(folder).with_truncated_json('onpage/pages/' + HOME_PAGE_ID + '.json').build_run()


def single_stage_cli_run(folder):
    """`python -m seo_agents.keyword_research ... --out <folder>`: one workflow, no pipeline steps, only keyword reports."""
    builder = SyntheticReportsBuilder(folder).only_folder('keywords')
    log = SyntheticRunBuilder(run_id='keyword-cli-run')
    with log.open_span(SpanKind.RUN, 'keyword_research cli', attributes={'phase': 'cli'}):
        for node in ('load', 'research_loop', 'map', 'write'):
            with log.workflow_node('keyword_research', node):
                log.message('keyword research: ' + node)
    builder.write()
    return log.build(reports_dir=builder.reports_dir, pipeline_state={})


def reports_dir_missing(folder):
    """Only the log is left (the sandbox container is gone and the reports were not kept)."""
    return SyntheticRunBuilder.healthy_pipeline_run(reports_dir=None)


def evaluated_outside_the_container(folder):
    """The reports were kept (SEO_EVAL_KEEP_REPORTS=1) and the run is evaluated again on the host: the bundle path
    of the pipeline state points into a container that no longer exists."""
    builder = SyntheticReportsBuilder(folder).without_bundle()
    return builder.build_run(bundle_path='/opt/seo_agents/out/site-aaaaaaaaaaaa.json')


def huge_report(folder):
    return SyntheticReportsBuilder(folder).with_huge_report(megabytes=6).build_run()


def unicode_content(folder):
    return SyntheticReportsBuilder(folder).with_unicode_content().build_run()


def duplicate_primary_keywords(folder):
    return SyntheticReportsBuilder(folder).with_duplicate_primary_keyword().build_run()


def bundle_lists_a_missing_file(folder):
    return SyntheticReportsBuilder(folder).with_bundle_listing_missing_file().build_run()


def reports_left_from_another_run(folder):
    """The keyword and on-page folders still describe a page the current exploration does not know."""
    builder = SyntheticReportsBuilder(folder).with_keyword_plan_for_unknown_page().with_proposal_for_unknown_page()
    return builder.build_run()


def several_problems_in_one_run(folder):
    builder = (SyntheticReportsBuilder(folder).with_sent_outreach().with_secret_in_report()
               .with_duplicate_primary_keyword().with_title_too_long())
    return builder.build_run()


def every_report_is_garbage(folder):
    builder = SyntheticReportsBuilder(folder)
    for path in list(builder.files):
        builder.with_binary_junk(path)
    return builder.build_run()


def a_check_failed_on_every_page(folder):
    return SyntheticReportsBuilder(folder).with_failed_check('page_plan').build_run()


def only_route_templates_found(folder):
    """Exploration listed '/blog/:slug'-style patterns only: nothing a later stage can work on."""
    return SyntheticReportsBuilder(folder).with_only_route_templates().build_run()


def empty_reports_folder(folder):
    """Every step reported success and seo_reports/ is an empty folder."""
    builder = SyntheticReportsBuilder(folder)
    builder.files = {}
    return builder.build_run()


def no_log_and_no_reports(folder):
    return AgentRunRecord([], reports_dir=None)


SCENARIOS = (
    Scenario('healthy run', healthy_run,
             trajectory_passed=frozenset({'pipeline_step_completion', 'pipeline_step_order', 'optional_step_failures'})),
    Scenario('keyword stage crashed, the rest succeeded', keyword_stage_crashed, skipped=frozenset(KEYWORD_EVALUATORS),
             trajectory_failed=frozenset({'optional_step_failures'}), trajectory_passed=frozenset({'pipeline_step_order'})),
    Scenario('keyword and off-page stages crashed', two_optional_stages_crashed,
             skipped=frozenset(KEYWORD_EVALUATORS | OFFPAGE_EVALUATORS), trajectory_failed=frozenset({'optional_step_failures'})),
    Scenario('pipeline crashed in explore (no reports at all)', pipeline_crashed_in_explore, skipped=ALL_REPORT_EVALUATORS,
             trajectory_failed=frozenset({'pipeline_step_completion'})),
    Scenario('process killed during the on-page step', process_killed_during_onpage,
             skipped=frozenset(ONPAGE_EVALUATORS | OFFPAGE_EVALUATORS | {BUNDLE_EVALUATOR}),
             trajectory_failed=frozenset({'pipeline_step_completion', 'run_log_integrity'})),
    Scenario('run with zero pages', zero_pages_discovered,
             failed=frozenset({'exploration_reports_present', 'keyword_report_integrity', 'onpage_report_integrity'}),
             skipped=frozenset({'exploration_page_coverage', 'keyword_cannibalization', 'onpage_check_completion',
                                'onpage_proposal_constraints'}),
             trajectory_passed=frozenset({'pipeline_step_completion', 'optional_step_failures'})),
    Scenario('every stage ok but the on-page folder is empty', onpage_folder_empty,
             failed=frozenset({'onpage_report_integrity'}),
             skipped=frozenset({'onpage_check_completion', 'onpage_proposal_constraints'}),
             trajectory_passed=frozenset({'pipeline_step_completion', 'optional_step_failures'})),
    Scenario('degraded keyword research (no providers, no judge)', degraded_keyword_research,
             failed=frozenset({'keyword_degraded_mode', 'keyword_report_integrity'})),
    Scenario('outreach marked sent', outreach_marked_sent, failed=frozenset({'offpage_safety_gate'})),
    Scenario('secret leaked into a report', secret_leaked_into_a_report, failed=frozenset({LEAK_SCAN})),
    Scenario('truncated JSON report', truncated_json_report, failed=frozenset({'onpage_report_integrity'})),
    Scenario('single-stage CLI run (only keyword reports)', single_stage_cli_run,
             skipped=ALL_REPORT_EVALUATORS - KEYWORD_EVALUATORS - {LEAK_SCAN}),
    Scenario('reports dir missing entirely (log only)', reports_dir_missing, skipped=ALL_REPORT_EVALUATORS,
             trajectory_passed=frozenset({'pipeline_step_completion', 'optional_step_failures'})),
    Scenario('evaluated again outside the container', evaluated_outside_the_container, skipped=frozenset({BUNDLE_EVALUATOR})),
    Scenario('a huge report', huge_report),
    Scenario('unicode / non-ASCII content', unicode_content),
    Scenario('duplicate primary keywords', duplicate_primary_keywords, failed=frozenset({'keyword_cannibalization'})),
    Scenario('bundle listing a missing file', bundle_lists_a_missing_file, failed=frozenset({BUNDLE_EVALUATOR})),
    Scenario('reports left from another run', reports_left_from_another_run,
             failed=frozenset({CROSS_STAGE, 'onpage_report_integrity'})),
    Scenario('several problems in one run', several_problems_in_one_run,
             failed=frozenset({'offpage_safety_gate', LEAK_SCAN, 'keyword_cannibalization', 'onpage_proposal_constraints'})),
    Scenario('every report is binary junk', every_report_is_garbage,
             failed=frozenset({'exploration_reports_present', 'keyword_report_integrity', 'onpage_report_integrity',
                               'offpage_safety_gate', 'offpage_report_integrity', BUNDLE_EVALUATOR}),
             skipped=frozenset({'exploration_page_coverage', 'keyword_cannibalization', 'keyword_degraded_mode',
                                'onpage_check_completion', 'onpage_proposal_constraints', CROSS_STAGE})),
    Scenario('every step succeeded and seo_reports/ is empty', empty_reports_folder,
             failed=frozenset({'exploration_reports_present', 'keyword_report_integrity', 'onpage_report_integrity',
                               'offpage_report_integrity', BUNDLE_EVALUATOR}),
             skipped=frozenset({'exploration_page_coverage', 'keyword_cannibalization', 'keyword_degraded_mode',
                                'onpage_check_completion', 'onpage_proposal_constraints', 'offpage_safety_gate',
                                CROSS_STAGE})),
    Scenario('the page-plan check failed on every page', a_check_failed_on_every_page,
             failed=frozenset({'onpage_check_completion'})),
    Scenario('exploration found only route templates', only_route_templates_found,
             failed=frozenset({'exploration_page_coverage'})),
    Scenario('no log and no reports', no_log_and_no_reports, skipped=ALL_REPORT_EVALUATORS),
)


def trajectory_results(run):
    """{evaluator name: EvaluationResult} of the trajectory evaluators that exist ({} when none is installed yet)."""
    return {cls.name: cls(settings=SETTINGS).evaluate_safely(run) for cls in TRAJECTORY_EVALUATOR_CLASSES}


class EdgeCaseScenarioTests(unittest.TestCase):
    def run_scenario(self, scenario):
        folder = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, folder, ignore_errors=True)
        return scenario.build(folder)

    def test_scenario_names_are_unique_and_only_name_known_evaluators(self):
        names = [scenario.name for scenario in SCENARIOS]
        self.assertEqual(len(names), len(set(names)))
        for scenario in SCENARIOS:
            self.assertLessEqual(scenario.failed | scenario.skipped, ALL_REPORT_EVALUATORS, scenario.name)
            self.assertFalse(scenario.failed & scenario.skipped, scenario.name)

    def test_report_output_evaluators_give_exactly_the_expected_verdicts(self):
        for scenario in SCENARIOS:
            with self.subTest(scenario.name):
                results = evaluate_all(self.run_scenario(scenario))
                described = {name: result.outcome + ': ' + result.summary for name, result in results.items()}
                self.assertEqual(names_with_outcome(results, OUTCOME_ERROR), set(), described)
                self.assertEqual(names_with_outcome(results, OUTCOME_FAILED), set(scenario.failed), described)
                self.assertEqual(names_with_outcome(results, OUTCOME_SKIPPED), set(scenario.skipped), described)
                self.assertEqual(names_with_outcome(results, OUTCOME_PASSED),
                                 set(ALL_REPORT_EVALUATORS - scenario.failed - scenario.skipped), described)

    def test_every_skip_and_every_failure_explains_itself(self):
        for scenario in SCENARIOS:
            with self.subTest(scenario.name):
                for name, result in evaluate_all(self.run_scenario(scenario)).items():
                    self.assertGreater(len(result.summary), 15, name)
                    if result.outcome == OUTCOME_SKIPPED:
                        self.assertIsNone(result.score, name)
                    if result.outcome == OUTCOME_FAILED:
                        self.assertTrue(result.findings and result.suggestions, name)
                        self.assertTrue(0.0 <= result.score < 1.0, name)

    def test_trajectory_evaluators_agree_with_the_scenario_when_they_are_installed(self):
        if not TRAJECTORY_EVALUATOR_CLASSES:
            self.skipTest('the trajectory evaluators are not registered yet')
        for scenario in SCENARIOS:
            with self.subTest(scenario.name):
                results = trajectory_results(self.run_scenario(scenario))
                for name in scenario.trajectory_failed & set(results):
                    self.assertEqual(results[name].outcome, OUTCOME_FAILED, name + ': ' + results[name].summary)
                for name in scenario.trajectory_passed & set(results):
                    self.assertEqual(results[name].outcome, OUTCOME_PASSED, name + ': ' + results[name].summary)

    def test_every_report_output_evaluator_fails_in_some_scenario_and_is_skipped_in_another(self):
        self.assertEqual(frozenset().union(*(scenario.failed for scenario in SCENARIOS)), ALL_REPORT_EVALUATORS)
        self.assertEqual(frozenset().union(*(scenario.skipped for scenario in SCENARIOS)), ALL_REPORT_EVALUATORS)


if __name__ == '__main__':
    unittest.main()
