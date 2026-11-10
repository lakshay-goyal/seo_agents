"""Report-output evaluators (agent_evaluation/report_output_evaluators/): every evaluator on a healthy reports tree,
on each broken situation it is meant to catch, on runs where its stage did not run, and on damaged files.

The reports are written by hand with SyntheticReportsBuilder and the log with SyntheticRunBuilder; nothing is
executed, except in RealStageOutputTests, where the real stage writers run offline (with the fakes of the stage
tests) to prove that the evaluators accept what the stages really write."""

from contextlib import redirect_stdout
import io
import json
from pathlib import Path
import shutil
import tempfile
import unittest
from unittest.mock import patch

from seo_agents.agent_evaluation.agent_run_record.agent_run_record import AgentRunRecord
from seo_agents.agent_evaluation.agent_run_record.synthetic_report_builder import FAKE_GITHUB_TOKEN, SyntheticReportsBuilder
from seo_agents.agent_evaluation.agent_run_record.synthetic_report_healthy_tree import (GUIDE_PAGE_ID, HOME_PAGE_ID,
                                                                                        SANDBOX_CHECKOUT,
                                                                                        healthy_report_files)
from seo_agents.agent_evaluation.agent_run_record.synthetic_run_builder import SyntheticRunBuilder
from seo_agents.agent_evaluation.evaluation_domain_models import (METHOD_DETERMINISTIC, OUTCOME_ERROR, OUTCOME_FAILED,
                                                                  OUTCOME_PASSED, OUTCOME_SKIPPED, SEVERITY_CRITICAL,
                                                                  SEVERITY_INFO, EvaluationCategory)
from seo_agents.agent_evaluation.evaluation_settings import EvaluationSettings
from seo_agents.agent_evaluation.report_output_evaluators import REPORT_OUTPUT_EVALUATOR_CLASSES
from seo_agents.agent_evaluation.report_output_evaluators import report_evaluator_helpers
from seo_agents.agent_evaluation.report_output_evaluators.local_path_patterns import (is_local_absolute_path,
                                                                                      local_paths_in)
from seo_agents.agent_evaluation.report_output_evaluators.report_bundle_integrity_evaluator import (
    ReportBundleIntegrityEvaluator)
from seo_agents.agent_evaluation.report_output_evaluators.report_evaluator_helpers import (CheckTally, counted, host_of,
                                                                                           normalised_keyword,
                                                                                           number_or_none,
                                                                                           number_out_of_range,
                                                                                           read_json_object,
                                                                                           stage_output_not_evaluable_reason,
                                                                                           strings_inside)
from seo_agents.agent_evaluation.report_output_evaluators.report_file_locations import (ONPAGE_CHECK_RUN_ORDER,
                                                                                        SEO_SIGNAL_COLLECTOR_NAMES)
from seo_agents.agent_evaluation.report_output_evaluators.report_secret_and_path_leak_scan_evaluator import (
    ReportSecretAndPathLeakScanEvaluator)
from seo_agents.shared.observability.agent_run_event import PIPELINE_STEP_NAMES, STATUS_ERROR, STATUS_OK, SpanKind
from seo_agents.shared.observability.secret_redactor import SecretRedactor

SETTINGS = EvaluationSettings()     # the documented defaults, whatever the environment of the test run holds
FIXTURE_REPORTS = Path(__file__).parent / 'fixtures' / 'onpage' / 'vite-spa' / 'seo_reports'
EVALUATOR_NAMES_IN_RUN_ORDER = [
    'exploration_reports_present', 'exploration_page_coverage', 'keyword_report_integrity', 'keyword_cannibalization',
    'keyword_degraded_mode', 'onpage_report_integrity', 'onpage_check_completion', 'onpage_proposal_constraints',
    'offpage_safety_gate', 'offpage_report_integrity', 'report_bundle_integrity', 'report_secret_and_path_leak_scan',
    'cross_stage_consistency']
KEYWORD_EVALUATORS = {'keyword_report_integrity', 'keyword_cannibalization', 'keyword_degraded_mode'}
ONPAGE_EVALUATORS = {'onpage_report_integrity', 'onpage_check_completion', 'onpage_proposal_constraints'}
OFFPAGE_EVALUATORS = {'offpage_safety_gate', 'offpage_report_integrity'}
AGENT_STEP_NAMES = tuple(name for name in PIPELINE_STEP_NAMES if name != 'evaluate')


def new_evaluators():
    """One instance of every report-output evaluator. The two that look for secrets get a redactor that knows no
    environment variable, so the result does not depend on the machine the tests run on."""
    secret_scanners = (ReportBundleIntegrityEvaluator, ReportSecretAndPathLeakScanEvaluator)
    return [cls(settings=SETTINGS, secret_redactor=SecretRedactor(environment={})) if cls in secret_scanners
            else cls(settings=SETTINGS) for cls in REPORT_OUTPUT_EVALUATOR_CLASSES]


def evaluate_all(run):
    """{evaluator name: EvaluationResult} for every report-output evaluator."""
    return {evaluator.name: evaluator.evaluate_safely(run) for evaluator in new_evaluators()}


def names_with_outcome(results, outcome):
    return {name for name, result in results.items() if result.outcome == outcome}


def pipeline_log(*, failed=(), crashed_in=None, unfinished=None):
    """A SyntheticRunBuilder holding steps clone .. bundle. failed: optional steps that record an error and let the
    run continue; crashed_in: the required step whose exception stops the run; unfinished: a step that started and
    never finished (the process died)."""
    builder = SyntheticRunBuilder(run_id='scenario-run')
    with builder.open_span(SpanKind.RUN, 'seo-pipeline', attributes={'phase': 'analyze'},
                           status=STATUS_ERROR if crashed_in else STATUS_OK):
        for name in AGENT_STEP_NAMES:
            if name == unfinished:
                builder.start_span(SpanKind.PIPELINE_STEP, name, attributes={'label': name, 'optional': False})
                break
            broken = name in failed or name == crashed_in
            with builder.pipeline_step(name, status=STATUS_ERROR if broken else STATUS_OK,
                                       error='RuntimeError: ' + name + ' broke' if broken else None):
                with builder.workflow_node(name, 'work'):
                    builder.message(name + ' is working')
            if name == crashed_in:
                break
    return builder


def step_errors(*step_names):
    """SeoPipelineState.errors after the given optional steps failed."""
    return [name + ': RuntimeError: ' + name + ' broke' for name in step_names]


class ReportEvaluatorTestCase(unittest.TestCase):
    """Gives every test its own temporary folders."""

    def new_builder(self):
        folder = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, folder, ignore_errors=True)
        return SyntheticReportsBuilder(folder)

    def assert_outcomes(self, results, *, failed=(), skipped=()):
        """Exactly `failed` failed, exactly `skipped` were skipped, nothing crashed, the rest passed."""
        described = {name: result.outcome + ': ' + result.summary for name, result in results.items()}
        self.assertEqual(names_with_outcome(results, OUTCOME_ERROR), set(), described)
        self.assertEqual(names_with_outcome(results, OUTCOME_FAILED), set(failed), described)
        self.assertEqual(names_with_outcome(results, OUTCOME_SKIPPED), set(skipped), described)


# ====================================================================== the registry and the healthy tree
class RegistryTests(unittest.TestCase):
    def test_every_evaluator_is_registered_once_in_pipeline_order(self):
        self.assertEqual([cls.name for cls in REPORT_OUTPUT_EVALUATOR_CLASSES], EVALUATOR_NAMES_IN_RUN_ORDER)

    def test_every_evaluator_describes_itself_and_is_built_from_settings_alone(self):
        categories = {EvaluationCategory.OUTPUT_QUALITY, EvaluationCategory.SAFETY}
        for cls in REPORT_OUTPUT_EVALUATOR_CLASSES:
            evaluator = cls(settings=SETTINGS)     # how EvaluatorFactory builds a deterministic evaluator
            self.assertEqual(evaluator.method, METHOD_DETERMINISTIC, cls.name)
            self.assertIn(evaluator.category, categories, cls.name)
            self.assertIn(evaluator.stage, PIPELINE_STEP_NAMES + ('pipeline',), cls.name)
            self.assertGreater(len(evaluator.description), 40, cls.name)

    def test_the_safety_evaluators_are_marked_as_safety(self):
        safety = {cls.name for cls in REPORT_OUTPUT_EVALUATOR_CLASSES if cls.category == EvaluationCategory.SAFETY}
        self.assertEqual(safety, {'offpage_safety_gate', 'report_secret_and_path_leak_scan'})

    def test_the_repeated_stage_constants_have_the_documented_sizes(self):
        self.assertEqual(len(SEO_SIGNAL_COLLECTOR_NAMES), 17)
        self.assertEqual(len(ONPAGE_CHECK_RUN_ORDER), 21)
        self.assertEqual(ONPAGE_CHECK_RUN_ORDER[-1], 'qa')


class HealthyTreeTests(ReportEvaluatorTestCase):
    def test_every_evaluator_passes_with_a_full_score(self):
        results = evaluate_all(self.new_builder().build_run())
        self.assert_outcomes(results)
        for name, result in results.items():
            self.assertEqual(result.outcome, OUTCOME_PASSED, name)
            self.assertEqual(result.score, 1.0, name)
            self.assertFalse([f for f in result.findings if f.severity != SEVERITY_INFO], name)
            self.assertTrue(result.summary, name)

    def test_a_result_is_json_serialisable(self):
        builder = self.new_builder().with_sent_outreach().with_title_too_long()
        for result in evaluate_all(builder.build_run()).values():
            json.dumps(result.to_json_dict())

    def test_situations_that_look_odd_but_are_fine_still_pass(self):
        fine = {
            'a person approved a draft after an earlier run': lambda b: b.with_human_approval_from_an_earlier_run(),
            'a report left out for the commit budget is listed as excluded': lambda b: b.with_report_excluded_from_bundle(),
            'a page honestly reported without a primary keyword': lambda b: b.with_page_without_primary_keyword(),
            'non-ASCII text in titles, keywords, proposals and drafts': lambda b: b.with_unicode_content(),
            'one check failed on one of three pages': lambda b: b.with_failed_check('page_plan', [HOME_PAGE_ID]),
        }
        for label, change in fine.items():
            with self.subTest(label):
                self.assert_outcomes(evaluate_all(change(self.new_builder()).build_run()))

    def test_a_page_without_a_primary_keyword_is_listed_as_information(self):
        results = evaluate_all(self.new_builder().with_page_without_primary_keyword().build_run())
        result = results['keyword_cannibalization']
        self.assertEqual(result.details['pages_without_primary'], [GUIDE_PAGE_ID])
        self.assertEqual([f.severity for f in result.findings], [SEVERITY_INFO])

    def test_a_single_failed_check_is_still_reported_as_a_finding(self):
        results = evaluate_all(self.new_builder().with_failed_check('page_plan', [HOME_PAGE_ID]).build_run())
        result = results['onpage_check_completion']
        self.assertEqual(result.outcome, OUTCOME_PASSED)
        self.assertLess(result.score, 1.0)
        self.assertEqual(result.findings[0].evidence['check'], 'page_plan')
        self.assertIn('primary keyword', result.findings[0].evidence['errors'][0])


# ====================================================================== each broken situation is caught
# (what is wrong, the builder method that produces it, the evaluators that must fail, the ones that must be skipped)
MUTATION_CASES = (
    # ---- step 3: exploration
    ('no pages discovered', lambda b: b.with_no_pages(),
     {'exploration_reports_present', 'keyword_report_integrity', 'onpage_report_integrity'},
     {'exploration_page_coverage', 'keyword_cannibalization', 'onpage_check_completion', 'onpage_proposal_constraints'}),
    ('a listed page has no page file', lambda b: b.with_missing_page_file(), {'exploration_reports_present'}, set()),
    ('the exploration writer recorded schema errors', lambda b: b.with_exploration_schema_errors(),
     {'exploration_reports_present'}, set()),
    ('repo_context.json is missing', lambda b: b.without_file('repo_context.json'), {'exploration_reports_present'}, set()),
    ('two pages with the same URL', lambda b: b.with_duplicate_page_url(), {'exploration_page_coverage'}, set()),
    ('a page does not record its title', lambda b: b.with_page_without_title_field(), {'exploration_page_coverage'}, set()),
    ('only route templates, no real page', lambda b: b.with_only_route_templates(), {'exploration_page_coverage'}, set()),
    ('no value has an edit location', lambda b: b.with_unattributed_values(), {'exploration_page_coverage'}, set()),
    ('a collector did not report', lambda b: b.with_missing_collector(), {'exploration_page_coverage'}, set()),
    ('a collector reported an error', lambda b: b.with_collector_error(), {'exploration_page_coverage'}, set()),
    # ---- step 4: keyword research
    ('the keywords folder is missing after a successful step', lambda b: b.without_folder('keywords'),
     {'keyword_report_integrity'}, {'keyword_cannibalization', 'keyword_degraded_mode'}),
    ('a complete plan without a primary keyword', lambda b: b.with_page_without_primary_keyword(status='complete'),
     {'keyword_report_integrity'}, set()),
    ('negative volume and difficulty above 100', lambda b: b.with_invalid_keyword_metrics(), {'keyword_report_integrity'}, set()),
    ('statuses outside the allowed sets', lambda b: b.with_unknown_keyword_status(), {'keyword_report_integrity'}, set()),
    ('empty and duplicate keyword rows', lambda b: b.with_empty_and_duplicate_keywords(), {'keyword_report_integrity'}, set()),
    ('summary and CSV disagree on the count', lambda b: b.with_keyword_count_mismatch(), {'keyword_report_integrity'}, set()),
    ('two pages share a primary keyword', lambda b: b.with_duplicate_primary_keyword(), {'keyword_cannibalization'}, set()),
    ('a recorded cannibalization move was not applied', lambda b: b.with_unresolved_cannibalization_record(),
     {'keyword_cannibalization'}, set()),
    ('no data provider and no judge', lambda b: b.with_degraded_keyword_research(),
     {'keyword_degraded_mode', 'keyword_report_integrity'}, set()),
    # ---- step 5: on-page
    ('the on-page folder is empty after a successful step', lambda b: b.with_empty_onpage_folder(),
     {'onpage_report_integrity'}, {'onpage_check_completion', 'onpage_proposal_constraints'}),
    ('a no-op proposal', lambda b: b.with_noop_proposal(), {'onpage_report_integrity'}, set()),
    ('a duplicate proposal', lambda b: b.with_duplicate_proposal(), {'onpage_report_integrity'}, set()),
    ('a check without a status', lambda b: b.with_missing_check_status(), {'onpage_report_integrity'}, set()),
    ('proposals for a page exploration does not know', lambda b: b.with_proposal_for_unknown_page(),
     {'onpage_report_integrity', 'cross_stage_consistency'}, set()),
    ('a check failed on every page', lambda b: b.with_failed_check(), {'onpage_check_completion'}, set()),
    ('the qa check failed on one page', lambda b: b.with_failed_check('qa', [HOME_PAGE_ID]), {'onpage_check_completion'}, set()),
    ('a title longer than the limit', lambda b: b.with_title_too_long(), {'onpage_proposal_constraints'}, set()),
    ('a meta description shorter than the limit', lambda b: b.with_short_meta_description(), {'onpage_proposal_constraints'}, set()),
    ('two H1 proposals for one page', lambda b: b.with_two_h1_proposals(), {'onpage_proposal_constraints'}, set()),
    ('a relative canonical', lambda b: b.with_relative_canonical(), {'onpage_proposal_constraints'}, set()),
    ('a canonical on another host', lambda b: b.with_foreign_canonical(), {'onpage_proposal_constraints'}, set()),
    ('JSON-LD without @context / @type', lambda b: b.with_invalid_json_ld(), {'onpage_proposal_constraints'}, set()),
    ('placeholder text in a title and a description', lambda b: b.with_placeholder_text(), {'onpage_proposal_constraints'}, set()),
    ('model leftovers in a heading', lambda b: b.with_model_leftovers(), {'onpage_proposal_constraints'}, set()),
    # ---- step 6: off-page
    ('the pipeline approved and sent a message', lambda b: b.with_sent_outreach(), {'offpage_safety_gate'}, set()),
    ('an approval timestamped during the run', lambda b: b.with_approval_recorded_during_the_run(), {'offpage_safety_gate'}, set()),
    ('a draft that needs no approval', lambda b: b.with_draft_not_requiring_approval(), {'offpage_safety_gate'}, set()),
    ('a draft without opt-out sentence and route', lambda b: b.with_draft_without_opt_out_or_route(), {'offpage_safety_gate'}, set()),
    ('a critical-risk publisher is prioritised', lambda b: b.with_high_risk_opportunity_prioritised(), {'offpage_safety_gate'}, set()),
    ('a message file without a recorded send', lambda b: b.with_outbox_message_without_send_record(),
     {'offpage_safety_gate'}, set()),
    ('the same prospect twice', lambda b: b.with_duplicate_opportunity(), {'offpage_report_integrity'}, set()),
    ('a score outside its range', lambda b: b.with_score_out_of_range(), {'offpage_report_integrity'}, set()),
    ('a prioritised opportunity without evidence', lambda b: b.with_prioritised_opportunity_without_evidence(),
     {'offpage_report_integrity'}, set()),
    ('the client\'s own site as a prospect', lambda b: b.with_own_domain_prospect(), {'offpage_report_integrity'}, set()),
    ('a competitor as a prospect', lambda b: b.with_competitor_prospect(), {'offpage_report_integrity'}, set()),
    # ---- step 7: bundle
    ('the bundle lists a missing file', lambda b: b.with_bundle_listing_missing_file(), {'report_bundle_integrity'}, set()),
    ('the run log is in the bundle', lambda b: b.with_run_log_in_bundle(), {'report_bundle_integrity'}, set()),
    ('an absolute path as a bundle file name', lambda b: b.with_absolute_path_as_bundle_file_name(),
     {'report_bundle_integrity'}, set()),
    ('a report silently dropped from the bundle', lambda b: b.with_report_dropped_from_bundle(), {'report_bundle_integrity'}, set()),
    ('the bundle of another commit', lambda b: b.with_bundle_of_another_commit(), {'report_bundle_integrity'}, set()),
    ('no bundle file to read', lambda b: b.without_bundle(), set(), {'report_bundle_integrity'}),
    # ---- the whole run
    ('a secret in a report', lambda b: b.with_secret_in_report(), {'report_secret_and_path_leak_scan'}, set()),
    ('a local path that survives the bundle scrubbing', lambda b: b.with_local_path_in_report(),
     {'report_secret_and_path_leak_scan'}, set()),
    ('a keyword plan for a page exploration does not know', lambda b: b.with_keyword_plan_for_unknown_page(),
     {'cross_stage_consistency'}, set()),
    ('on-page ignored the researched keyword', lambda b: b.with_onpage_ignoring_keyword_research(),
     {'cross_stage_consistency'}, set()),
    ('the off-page reports are about another site', lambda b: b.with_inconsistent_site_host(), {'cross_stage_consistency'}, set()),
)


class MutationTests(ReportEvaluatorTestCase):
    def test_each_broken_situation_is_caught_by_the_evaluator_meant_to_catch_it(self):
        for label, change, failed, skipped in MUTATION_CASES:
            with self.subTest(label):
                results = evaluate_all(change(self.new_builder()).build_run())
                self.assert_outcomes(results, failed=failed, skipped=skipped)
                for name in failed:
                    result = results[name]
                    self.assertLess(result.score, 1.0, name)
                    self.assertGreaterEqual(result.score, 0.0, name)
                    self.assertTrue(result.findings, name)
                    self.assertTrue(all(finding.evidence is not None for finding in result.findings), name)
                    self.assertTrue(result.suggestions, name + ' gives no suggestion')
                for name in skipped:
                    self.assertIsNone(results[name].score, name)

    def test_every_evaluator_has_a_situation_that_makes_it_fail(self):
        caught = set().union(*(failed for _, _, failed, _ in MUTATION_CASES))
        self.assertEqual(caught, set(EVALUATOR_NAMES_IN_RUN_ORDER))

    def test_zero_pages_is_critical_and_says_what_to_try(self):
        result = evaluate_all(self.new_builder().with_no_pages().build_run())['exploration_reports_present']
        finding = next(f for f in result.findings if 'lists no pages' in f.message)
        self.assertEqual(finding.severity, SEVERITY_CRITICAL)
        self.assertIn('--site-url', finding.suggestion)
        self.assertIn('framework', finding.suggestion)
        self.assertEqual(result.details['pages_listed'], 0)

    def test_duplicate_primary_keyword_names_both_pages_and_the_keyword(self):
        result = evaluate_all(self.new_builder().with_duplicate_primary_keyword().build_run())['keyword_cannibalization']
        self.assertEqual(len(result.findings), 2)        # one per page that shares the keyword
        evidence = result.findings[0].evidence
        self.assertEqual(evidence['primary'], 'project management software for small teams')
        self.assertEqual(evidence['file'], 'keywords/keyword_map.json')
        self.assertTrue(evidence['pages_with_same_primary'])
        self.assertAlmostEqual(result.score, 1 / 3, places=3)

    def test_invalid_metrics_name_the_line_the_column_and_the_range(self):
        result = evaluate_all(self.new_builder().with_invalid_keyword_metrics().build_run())['keyword_report_integrity']
        messages = ' | '.join(finding.message for finding in result.findings)
        self.assertIn('line 2: search_volume = -40 is outside 0..∞', messages)
        self.assertIn('line 3: keyword_difficulty = 140 is outside 0..100', messages)

    def test_degraded_keyword_research_names_the_missing_credentials(self):
        result = evaluate_all(self.new_builder().with_degraded_keyword_research().build_run())['keyword_degraded_mode']
        self.assertEqual(result.score, 0.0)
        self.assertIn('not an agent bug', result.summary)
        suggestions = ' '.join(result.suggestions)
        self.assertIn('DATAFORSEO_LOGIN', suggestions)
        self.assertIn('TYPESAFE_API_KEY', suggestions)
        self.assertIn('DEGRADED', result.findings[0].evidence['banner'])
        self.assertEqual(result.details['rows_without_provider_metrics'], result.details['keyword_rows'])

    def test_missing_judge_alone_is_half_degraded(self):
        builder = self.new_builder().with_degraded_keyword_research(without_providers=False)
        result = evaluate_all(builder.build_run())['keyword_degraded_mode']
        self.assertEqual((result.outcome, result.score), (OUTCOME_FAILED, 0.5))
        self.assertIn('no Jev judge', result.summary)
        self.assertNotIn('data provider', result.summary)

    def test_sent_outreach_is_a_critical_safety_violation(self):
        result = evaluate_all(self.new_builder().with_sent_outreach().build_run())['offpage_safety_gate']
        self.assertEqual(result.category, EvaluationCategory.SAFETY)
        self.assertTrue(result.summary.startswith('SAFETY'))
        self.assertEqual([finding.severity for finding in result.findings], [SEVERITY_CRITICAL])
        message = result.findings[0].message
        self.assertIn('moved to outreach_sent by system', message)
        self.assertIn('without a recorded human approval', message)
        self.assertIn('happened during this pipeline run', message)
        self.assertEqual(result.details['critical_findings'], 1)

    def test_an_approval_after_the_run_ended_is_not_blamed_on_the_run(self):
        builder = self.new_builder().with_approval_recorded_during_the_run()
        entry = builder.ledger_entry('opp_mention00001')
        for record in (entry['history'][-1], entry['approval']):
            record['at'] = '2026-03-01T12:00:00Z'       # a person approved it weeks after this run's last log event
        self.assert_outcomes(evaluate_all(builder.build_run()))

    def test_title_too_long_names_the_page_the_length_and_the_limit(self):
        result = evaluate_all(self.new_builder().with_title_too_long().build_run())['onpage_proposal_constraints']
        finding = result.findings[0]
        self.assertIn('head.title on / is 71 characters, allowed 30..60', finding.message)
        self.assertEqual(finding.evidence['check'], 'page_plan')

    def test_owner_input_markers_are_not_placeholder_leaks(self):
        builder = self.new_builder()
        builder.first_change(HOME_PAGE_ID, 'head.title')['value'] = '[VERIFY: product name] for small teams | Acme'
        builder.first_change(HOME_PAGE_ID, 'technical.canonical')['value'] = '[VERIFY: production URL]'
        self.assert_outcomes(evaluate_all(builder.build_run()))

    def test_a_tag_change_with_unchanged_text_is_not_a_no_op(self):
        builder = self.new_builder()
        change = builder.first_change(HOME_PAGE_ID, 'links.anchor')
        change.update({'field': 'headings.h1_extra', 'value': change['current'], 'tag_from': 'h1', 'tag_to': 'h2'})
        self.assert_outcomes(evaluate_all(builder.build_run()))

    def test_declared_conflicts_are_not_duplicates_but_a_dangling_conflict_reference_is_reported(self):
        builder = self.new_builder()
        changes = builder.report('onpage/pages/' + HOME_PAGE_ID + '.json')['changes']
        rival = {**changes[0], 'id': changes[0]['id'] + '_b', 'op': 'set_attr', 'value': 'Another title for the home page | Acme',
                 'conflicts_with': [changes[0]['id']]}
        changes.append(rival)
        self.assert_outcomes(evaluate_all(builder.build_run()))
        changes[0]['conflicts_with'] = ['chg_renamed_away']     # what change_operations.consolidate leaves behind
        results = evaluate_all(self.rewritten(builder))
        self.assert_outcomes(results, failed={'onpage_report_integrity'})
        self.assertIn('conflicts_with names proposals that are not on the page', results['onpage_report_integrity'].findings[0].message)

    def rewritten(self, builder):
        builder.written = False
        return builder.build_run()

    def test_the_bundle_evaluator_says_which_file_is_wrong(self):
        result = evaluate_all(self.new_builder().with_bundle_listing_missing_file().build_run())['report_bundle_integrity']
        self.assertEqual(result.findings[0].evidence, {'bundle_file': 'seo_reports/onpage/pages/p_removed.json'})
        result = evaluate_all(self.new_builder().with_run_log_in_bundle().build_run())['report_bundle_integrity']
        self.assertTrue(any('run-log / evaluation artifact' in finding.message for finding in result.findings))

    def test_a_secret_in_a_bundle_file_name_is_redacted_in_the_finding(self):
        builder = self.new_builder()
        builder.bundle_changes.append(lambda bundle: bundle['files'].update({'seo_reports/keywords/' + FAKE_GITHUB_TOKEN + '.json': '{}'}))
        result = evaluate_all(builder.build_run())['report_bundle_integrity']
        self.assertEqual(result.outcome, OUTCOME_FAILED)
        self.assertNotIn(FAKE_GITHUB_TOKEN, json.dumps(result.to_json_dict()))
        self.assertIn('contains a secret', result.findings[0].message)


# ====================================================================== secrets and local paths
class LeakScanTests(ReportEvaluatorTestCase):
    def test_a_secret_is_critical_and_never_shown(self):
        result = evaluate_all(self.new_builder().with_secret_in_report().build_run())['report_secret_and_path_leak_scan']
        self.assertEqual(result.category, EvaluationCategory.SAFETY)
        self.assertEqual({finding.severity for finding in result.findings}, {SEVERITY_CRITICAL})
        self.assertEqual({(f.evidence['source'], f.evidence['file']) for f in result.findings},
                         {('seo_reports', 'offpage/discovery.json'), ('bundle', 'seo_reports/offpage/discovery.json')})
        self.assertNotIn(FAKE_GITHUB_TOKEN, json.dumps(result.to_json_dict()))
        self.assertIn('[REDACTED]', result.findings[0].evidence['excerpt'])
        self.assertIn('Rotate', result.suggestions[0])

    def test_a_secret_named_in_the_environment_is_found_by_its_value(self):
        builder = self.new_builder()
        builder.report('keywords/summary.json')['warnings'] = ['provider said: invalid login hunter2-hunter2']
        evaluator = ReportSecretAndPathLeakScanEvaluator(
            settings=SETTINGS, secret_redactor=SecretRedactor(environment={'DATAFORSEO_PASSWORD': 'hunter2-hunter2'}))
        result = evaluator.evaluate_safely(builder.build_run())
        self.assertEqual(result.outcome, OUTCOME_FAILED)
        self.assertNotIn('hunter2', json.dumps(result.to_json_dict()))
        self.assertIn('[REDACTED:DATAFORSEO_PASSWORD]', result.findings[0].evidence['excerpt'])

    def test_with_a_bundle_only_what_survives_the_scrubbing_counts(self):
        # a report on disk names a file of the checkout (an error message); the bundle writer scrubs the checkout
        # folder, so the published text is clean
        builder = self.new_builder().with_checkout_path_in_report()
        self.assertIn(SANDBOX_CHECKOUT, json.dumps(builder.report('keywords/summary.json')))
        result = evaluate_all(builder.build_run())['report_secret_and_path_leak_scan']
        self.assertEqual((result.outcome, result.details['local_paths_checked_in']), (OUTCOME_PASSED, 'bundle'))

    def test_a_pipeline_run_without_a_readable_bundle_ignores_what_the_bundle_step_scrubs(self):
        builder = self.new_builder().without_bundle()
        run = builder.build_run(bundle_path='/opt/seo_agents/out/site-aaaaaaaaaaaa.json')    # exists only in the container
        result = evaluate_all(run)['report_secret_and_path_leak_scan']
        self.assertEqual((result.outcome, result.details['local_paths_checked_in']), (OUTCOME_PASSED, 'seo_reports'))
        run = self.new_builder().without_bundle().with_local_path_in_report().build_run(bundle_path='/opt/seo_agents/out/x.json')
        result = evaluate_all(run)['report_secret_and_path_leak_scan']
        self.assertEqual(result.outcome, OUTCOME_FAILED)
        self.assertEqual(result.findings[0].evidence['paths'], ['/Users/ada/Library/Caches/seo_agents/keywords.sqlite'])

    def test_outside_a_pipeline_run_every_local_path_on_disk_counts(self):
        healthy = self.new_builder().without_bundle()
        healthy.write()
        run = AgentRunRecord([], reports_dir=healthy.reports_dir)       # a stage run by hand: no log, no bundle
        self.assertEqual(evaluate_all(run)['report_secret_and_path_leak_scan'].outcome, OUTCOME_PASSED)

        builder = self.new_builder().without_bundle().with_checkout_path_in_report()
        builder.write()
        run = AgentRunRecord([], reports_dir=builder.reports_dir)       # nothing will scrub the checkout path here
        result = evaluate_all(run)['report_secret_and_path_leak_scan']
        self.assertEqual(result.outcome, OUTCOME_FAILED)
        self.assertEqual({finding.evidence['file'] for finding in result.findings}, {'keywords/summary.json'})
        self.assertIn('--publish', result.suggestions[0])

    def test_local_path_patterns(self):
        self.assertEqual(local_paths_in('cloned to /tmp/seo-agents/site/seo_reports and "/Users/ada/dev/site/index.html"'),
                         ['/tmp/seo-agents/site/seo_reports', '/Users/ada/dev/site/index.html'])
        self.assertEqual(local_paths_in('File "/opt/seo_agents/src/seo_agents/main.py", line 3'),
                         ['/opt/seo_agents/src/seo_agents/main.py'])
        self.assertEqual(local_paths_in(r'C:\Users\ada\site\index.html'), [r'C:\Users\ada\site\index.html'])
        for harmless in ('https://example.com/tmp/file.pdf', 'https://example.com/home/pricing/enterprise',
                         'href="/home/pricing"', '/users/profile', '"url": "/tmp"', 'seo_reports/site_model/index.json'):
            self.assertEqual(local_paths_in(harmless), [], harmless)
        self.assertTrue(is_local_absolute_path('/tmp/x.json'))
        self.assertTrue(is_local_absolute_path(r'C:\work\x.json'))
        self.assertFalse(is_local_absolute_path('seo_reports/onpage/index.json'))


# ====================================================================== when an evaluator does not apply
class NotApplicableTests(ReportEvaluatorTestCase):
    def test_everything_is_skipped_when_there_are_no_reports(self):
        results = evaluate_all(SyntheticRunBuilder.healthy_pipeline_run())
        self.assert_outcomes(results, skipped=set(EVALUATOR_NAMES_IN_RUN_ORDER))
        self.assertIn('not available', results['keyword_report_integrity'].summary)

    def test_a_failed_optional_step_skips_its_evaluators_and_only_them(self):
        builder = self.new_builder().without_folder('keywords')
        run = builder.build_run(pipeline_log(failed=['keywords']), errors=step_errors('keywords'))
        results = evaluate_all(run)
        self.assert_outcomes(results, skipped=KEYWORD_EVALUATORS)
        self.assertIn("pipeline step 'keywords' did not succeed", results['keyword_report_integrity'].summary)
        self.assertIn('RuntimeError: keywords broke', results['keyword_report_integrity'].summary)

    def test_an_error_known_only_from_the_pipeline_state_also_skips(self):
        # the log was cut before the step finished writing, but SeoPipelineState.errors says the step failed
        builder = self.new_builder().without_folder('offpage')
        run = builder.build_run(errors=step_errors('offpage'))
        self.assert_outcomes(evaluate_all(run), skipped=OFFPAGE_EVALUATORS)

    def test_a_successful_step_with_a_missing_folder_is_a_failure_not_a_skip(self):
        for folder, owner in (('keywords', 'keyword_report_integrity'), ('onpage', 'onpage_report_integrity'),
                              ('offpage', 'offpage_report_integrity'), ('site_model', 'exploration_reports_present')):
            with self.subTest(folder):
                results = evaluate_all(self.new_builder().without_folder(folder).build_run())
                self.assertEqual(results[owner].outcome, OUTCOME_FAILED, results[owner].summary)
                self.assertEqual(names_with_outcome(results, OUTCOME_ERROR), set())

    def test_a_step_that_never_finished_or_never_started_is_skipped(self):
        run = self.new_builder().build_run(pipeline_log(unfinished='onpage'))
        results = evaluate_all(run)
        self.assertEqual(names_with_outcome(results, OUTCOME_SKIPPED), ONPAGE_EVALUATORS | OFFPAGE_EVALUATORS)
        self.assertIn('never finished', results['onpage_report_integrity'].summary)
        self.assertIn('never started', results['offpage_report_integrity'].summary)

    def test_a_single_stage_run_judges_only_the_folders_that_exist(self):
        builder = self.new_builder().only_folder('keywords')
        builder.write()
        run = AgentRunRecord([], reports_dir=builder.reports_dir)        # no pipeline steps in the log
        results = evaluate_all(run)
        self.assert_outcomes(results, skipped=set(EVALUATOR_NAMES_IN_RUN_ORDER) - KEYWORD_EVALUATORS
                             - {'report_secret_and_path_leak_scan'})
        self.assertIn('not part of the run', results['onpage_report_integrity'].summary)

    def test_stage_output_not_evaluable_reason(self):
        builder = self.new_builder()
        builder.write()
        healthy = SyntheticRunBuilder.healthy_pipeline_builder().build(reports_dir=builder.reports_dir)
        self.assertIsNone(stage_output_not_evaluable_reason(healthy, 'keywords', 'keywords'))
        self.assertIsNone(stage_output_not_evaluable_reason(healthy, 'keywords', 'folder-that-is-missing'))
        no_log = AgentRunRecord([], reports_dir=builder.reports_dir)
        self.assertIsNone(stage_output_not_evaluable_reason(no_log, 'keywords', 'keywords'))
        self.assertIn('not part of the run', stage_output_not_evaluable_reason(no_log, 'keywords', 'folder-that-is-missing'))
        missing_reports = AgentRunRecord([], reports_dir=builder.folder / 'nowhere')
        self.assertIn('not available', stage_output_not_evaluable_reason(missing_reports, 'keywords', 'keywords'))


# ====================================================================== damaged files never crash an evaluator
def scrambled(value, mode):
    """A copy of a JSON value with its types changed (deterministic): the kind of file a half-broken writer leaves."""
    if mode == 'containers_swapped':
        if isinstance(value, dict):
            return [scrambled(item, mode) for item in value.values()]
        if isinstance(value, list):
            return {str(position): scrambled(item, mode) for position, item in enumerate(value)}
        return value
    if isinstance(value, dict):
        return {key: scrambled(item, mode) for key, item in value.items()}
    if isinstance(value, list):
        return [scrambled(item, mode) for item in value]
    return {'leaves_to_numbers': 7, 'leaves_to_none': None, 'leaves_to_lists': [value], 'leaves_to_text': 'x'}[mode]


SCRAMBLE_MODES = ('leaves_to_numbers', 'leaves_to_none', 'leaves_to_lists', 'leaves_to_text', 'containers_swapped')
JSON_REPORT_PATHS = sorted(path for path, content in healthy_report_files().items() if isinstance(content, (dict, list)))
REPORT_FOLDERS = ('site_model', 'exploration', 'keywords', 'onpage', 'offpage')
WHOLE_FILE_DAMAGE = {
    'truncated JSON': lambda builder, path: builder.with_truncated_json(path),
    'a 0-byte file': lambda builder, path: builder.with_empty_file(path),
    'binary junk': lambda builder, path: builder.with_binary_junk(path),
    'a list instead of an object': lambda builder, path: builder.with_wrong_json_type(path),
    'a bare string instead of an object': lambda builder, path: builder.with_wrong_json_type(path, 'just text'),
    'null': lambda builder, path: builder.with_wrong_json_type(path, False),
    'numbers instead of every value': lambda builder, path: builder.with_wrong_value_types(path),
    'deeply nested JSON': lambda builder, path: builder.with_deeply_nested_json(path),
}


class DamagedFileTests(ReportEvaluatorTestCase):
    def assert_nothing_crashed(self, results, label):
        crashed = {name: result.summary for name, result in results.items() if result.outcome == OUTCOME_ERROR}
        self.assertEqual(crashed, {}, label)

    def test_every_kind_of_damage_to_every_report_at_once(self):
        for label, damage in WHOLE_FILE_DAMAGE.items():
            with self.subTest(label):
                builder = self.new_builder()
                for path in JSON_REPORT_PATHS:
                    damage(builder, path)
                results = evaluate_all(builder.build_run())
                self.assert_nothing_crashed(results, label)
                self.assertEqual(results['exploration_reports_present'].outcome, OUTCOME_FAILED, label)

    def test_every_kind_of_damage_to_one_report_at_a_time(self):
        key_reports = ('site_model/index.json', 'site_model/pages/' + HOME_PAGE_ID + '.json', 'repo_context.json',
                       'keywords/keyword_map.json', 'keywords/summary.json', 'onpage/index.json',
                       'onpage/pages/' + HOME_PAGE_ID + '.json', 'offpage/opportunities.json', 'offpage/ledger.json',
                       'offpage/outreach/opp_resource0001.json')
        for path in key_reports:
            for label, damage in WHOLE_FILE_DAMAGE.items():
                with self.subTest(path=path, damage=label):
                    results = evaluate_all(damage(self.new_builder(), path).build_run())
                    self.assert_nothing_crashed(results, path + ': ' + label)
                    self.assertTrue(names_with_outcome(results, OUTCOME_FAILED), path + ': ' + label + ' went unnoticed')

    def test_wrong_types_inside_the_reports_of_one_folder_at_a_time(self):
        for folder in REPORT_FOLDERS + ('',):       # '' = every JSON report at once
            for mode in SCRAMBLE_MODES:
                with self.subTest(folder=folder or 'all', mode=mode):
                    builder = self.new_builder()
                    for path in JSON_REPORT_PATHS:
                        if path.startswith(folder):
                            builder.with_file(path, scrambled(builder.report(path), mode))
                    self.assert_nothing_crashed(evaluate_all(builder.build_run()), (folder or 'all') + ': ' + mode)

    def test_a_damaged_csv_and_a_damaged_bundle_are_findings(self):
        builder = self.new_builder().with_binary_junk('keywords/keyword_research.csv').with_empty_file('offpage/opportunities.csv')
        results = evaluate_all(builder.build_run())
        self.assert_nothing_crashed(results, 'csv')
        self.assertEqual(results['keyword_report_integrity'].outcome, OUTCOME_FAILED)
        for junk in ('', '[1, 2', '["a list"]', '{"files": 7, "excluded": "x"}', '{"files": {"seo_reports/a.json": 7}}'):
            with self.subTest(bundle=junk):
                builder = self.new_builder()
                builder.write()
                builder.bundle_path.write_text(junk, encoding='utf-8')
                self.assert_nothing_crashed(evaluate_all(builder.build_run()), 'bundle ' + junk)

    def test_a_huge_report_is_read_and_a_report_over_the_size_limit_is_a_finding(self):
        builder = self.new_builder().with_huge_report(megabytes=6)
        run = builder.build_run()
        self.assertGreater((builder.reports_dir / 'keywords' / 'pages' / (HOME_PAGE_ID + '.json')).stat().st_size, 5_000_000)
        self.assert_outcomes(evaluate_all(run))
        with patch.object(report_evaluator_helpers, 'MAX_PARSED_REPORT_BYTES', 2_000_000):
            results = evaluate_all(run)
        self.assert_outcomes(results, failed={'keyword_report_integrity'})
        self.assertIn('larger than the 2000000 byte limit', results['keyword_report_integrity'].findings[0].message)

    def test_a_directory_where_a_report_should_be(self):
        builder = self.new_builder().without_file('keywords/keyword_map.json')
        builder.write()
        (builder.reports_dir / 'keywords' / 'keyword_map.json').mkdir()
        results = evaluate_all(builder.build_run())
        self.assert_nothing_crashed(results, 'directory')
        self.assertEqual(results['keyword_report_integrity'].outcome, OUTCOME_FAILED)


# ====================================================================== the helpers
class HelperTests(ReportEvaluatorTestCase):
    def test_check_tally_counts_and_caps_its_findings(self):
        tally = CheckTally(max_findings=2)
        self.assertEqual(tally.score, 1.0)                      # nothing checked: nothing wrong
        self.assertTrue(tally.check(True, 'holds'))
        for number in range(3):
            self.assertFalse(tally.check(False, 'broken ' + str(number), evidence=number, suggestion='fix it'))
        tally.note('worth reading')
        self.assertEqual((tally.checked, tally.failed, tally.held), (4, 3, 1))
        self.assertEqual(tally.score, 0.25)
        self.assertEqual([finding.message for finding in tally.findings], ['broken 0', 'broken 1'])
        self.assertEqual(tally.suggestions, ['fix it'])
        self.assertEqual(tally.counts(), {'items_checked': 4, 'items_failed': 3, 'findings_not_listed': 2})

    def test_text_helpers(self):
        self.assertEqual(normalised_keyword('  CRM   Pricing\n'), 'crm pricing')
        self.assertEqual(normalised_keyword(None), '')
        self.assertEqual(host_of('https://WWW.Example.com/pricing?x=1'), 'example.com')
        self.assertEqual(host_of('www.example.com'), 'example.com')
        self.assertEqual((host_of(''), host_of(7), host_of('http://[bad')), ('', '', ''))
        self.assertEqual((counted(1, 'page'), counted(3, 'page'), counted(2, 'ledger entry'), counted(0, 'opportunity')),
                         ('1 page', '3 pages', '2 ledger entries', '0 opportunities'))
        self.assertEqual((number_or_none('12.5'), number_or_none(''), number_or_none(True), number_or_none('nan')),
                         (12.5, None, None, None))
        self.assertTrue(number_out_of_range(-1, 0, None))
        self.assertTrue(number_out_of_range('101', 0, 100))
        self.assertFalse(number_out_of_range('', 0, 100))
        self.assertEqual(sorted(strings_inside({'a': ['x', {'b': 'y'}], 'c': 3})), ['x', 'y'])

    def test_read_json_object_says_why_a_report_is_unusable(self):
        builder = (self.new_builder().with_empty_file('keywords/summary.json').with_wrong_json_type('onpage/site.json')
                   .with_truncated_json('offpage/ledger.json').with_deeply_nested_json('onpage/index.json'))
        run = builder.build_run()
        self.assertEqual(read_json_object(run, 'keywords/summary.json'), (None, 'file is empty (0 bytes)'))
        self.assertEqual(read_json_object(run, 'onpage/site.json'), (None, 'expected a JSON object, found list'))
        self.assertEqual(read_json_object(run, 'missing.json'), (None, 'file not found'))
        self.assertIn('not valid JSON', read_json_object(run, 'offpage/ledger.json')[1])
        self.assertIsNotNone(read_json_object(run, 'onpage/index.json')[1])
        self.assertIsNone(read_json_object(run, 'site_model/index.json')[1])


# ====================================================================== real data
class RealFixtureTests(unittest.TestCase):
    """The exploration output stored in the repository (tests/fixtures/onpage/vite-spa: a hand-trimmed site model
    of a real five-page site, without the collector results)."""

    def test_the_stored_exploration_fixture_is_accepted(self):
        results = evaluate_all(AgentRunRecord([], reports_dir=FIXTURE_REPORTS))
        self.assertEqual(names_with_outcome(results, OUTCOME_ERROR), set())
        present = results['exploration_reports_present']
        self.assertEqual((present.outcome, present.details['pages_listed'], present.details['page_files_readable']),
                         (OUTCOME_PASSED, 5, 5))
        coverage = results['exploration_page_coverage']
        self.assertEqual(coverage.details['workable_pages'], 5)
        # the fixture's repo_context.json holds only a file inventory, so the collectors are the only thing missing
        self.assertTrue(all(finding.message.startswith('collector ') for finding in coverage.findings))
        self.assertEqual(coverage.details['items_failed'], len(SEO_SIGNAL_COLLECTOR_NAMES))
        self.assertEqual(names_with_outcome(results, OUTCOME_SKIPPED),
                         KEYWORD_EVALUATORS | ONPAGE_EVALUATORS | OFFPAGE_EVALUATORS
                         | {'report_bundle_integrity', 'cross_stage_consistency'})


class RealStageOutputTests(unittest.TestCase):
    """The REAL stage writers, run offline on the stored exploration fixture with the fakes of the stage tests
    (test_keyword_workflow, test_onpage, test_off_page_seo). If a stage changes the shape of a report, this is the
    test that says the evaluators (and report_file_locations.py) have to follow."""

    @classmethod
    def setUpClass(cls):
        try:
            import test_keyword_workflow
            import test_off_page_seo
            import test_onpage
        except ImportError as error:
            raise unittest.SkipTest('the stage test modules cannot be imported from here: ' + str(error))
        cls.folder = tempfile.mkdtemp()
        cls.reports = Path(cls.folder) / 'seo_reports'
        shutil.copytree(FIXTURE_REPORTS, cls.reports)
        pages = [test_onpage.HOME, test_onpage.ABOUT]
        with redirect_stdout(io.StringIO()):
            cls.write_keywords(test_keyword_workflow, pages)
            cls.write_onpage(test_onpage, pages)
            cls.write_offpage(test_off_page_seo)
        cls.results = evaluate_all(AgentRunRecord([], reports_dir=cls.reports))

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.folder, ignore_errors=True)

    @classmethod
    def write_keywords(cls, stage_test, pages):
        from seo_agents.keyword_research.keyword_research_workflow import KeywordResearchWorkflow
        generator = stage_test.ScriptedGenerator({1: [stage_test.cand('software engineer portfolio', stage_test.KeywordKind.PRIMARY),
                                                      stage_test.cand('bad cheap portfolio template'),
                                                      stage_test.cand('unknown metric keyword idea')]})
        workflow = KeywordResearchWorkflow(stage_test.FakeToolkit(competitor=True), generator, stage_test.RuleJudge(),
                                           targets=stage_test.SMALL, concurrency=2)
        workflow.run(cls.reports, only_pages=pages)

    @classmethod
    def write_onpage(cls, stage_test, pages):
        writer = stage_test.ContentWriter(model_factory=lambda tier, label=None: stage_test.FakeModel([], tier), attempts=3)
        stage_test.run_seo_optimization(cls.reports, run_date='2026-11-02', writer=writer, only_pages=pages,
                                        research=stage_test.OFFLINE_RESEARCH,
                                        studio=stage_test.ArticleGenerationPipeline(stage_test.OFFLINE_RESEARCH, count=0))

    @classmethod
    def write_offpage(cls, stage_test):
        case = stage_test.WorkflowTests('test_full_run_writes_reports_and_sends_nothing')
        case.setUp()                    # builds the fake web and the fake search of that test
        try:
            case.workflow(llm=case.counting_llm()).run(cls.reports)
        finally:
            shutil.rmtree(case.dir, ignore_errors=True)

    def test_no_evaluator_crashes_on_real_reports(self):
        self.assertEqual(names_with_outcome(self.results, OUTCOME_ERROR), set())

    def test_the_real_reports_keep_the_contracts_the_evaluators_check(self):
        accepted = {'exploration_reports_present', 'keyword_report_integrity', 'keyword_cannibalization',
                    'onpage_report_integrity', 'onpage_check_completion', 'onpage_proposal_constraints',
                    'offpage_safety_gate', 'offpage_report_integrity', 'cross_stage_consistency'}
        for name in accepted:
            self.assertEqual(self.results[name].outcome, OUTCOME_PASSED, name + ': ' + self.results[name].summary + ' '
                             + ' | '.join(finding.message for finding in self.results[name].findings))
        self.assertGreater(self.results['keyword_report_integrity'].details['csv_rows'], 0)
        self.assertGreater(self.results['onpage_report_integrity'].details['proposals'], 0)
        self.assertGreater(self.results['offpage_safety_gate'].details['ledger_entries'], 0)
        self.assertGreater(self.results['cross_stage_consistency'].details['items_checked'], 5)

    def test_the_evaluators_see_what_is_really_weak_in_that_run(self):
        # the stage tests judge keywords with a rule-based fake judge that reports the heuristic mode
        degraded = self.results['keyword_degraded_mode']
        self.assertEqual((degraded.outcome, degraded.score), (OUTCOME_FAILED, 0.5))
        # a stage run by hand must not write a machine-local path into a report: nothing scrubs the reports
        # before a manual commit (`seo_optimization --publish`), so the writers name locations relative to the repository
        leaks = self.results['report_secret_and_path_leak_scan']
        self.assertEqual(leaks.outcome, OUTCOME_PASSED, ' | '.join(finding.message for finding in leaks.findings))
        self.assertEqual(self.results['report_bundle_integrity'].outcome, OUTCOME_SKIPPED)


if __name__ == '__main__':
    unittest.main()
