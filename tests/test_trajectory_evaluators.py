"""Trajectory evaluators (agent_evaluation/trajectory_evaluators/): every evaluator on a healthy run, on at least one
failing run and on its edge cases (empty log, a single-stage CLI run, a crash, two processes in one log, an
evaluation that is still running). Runs are written by hand with SyntheticRunBuilder; nothing is executed."""

from dataclasses import replace
from datetime import datetime, timezone
import json
import unittest

from seo_agents.agent_evaluation.agent_run_record.agent_run_record import AgentRunRecord
from seo_agents.agent_evaluation.agent_run_record.synthetic_run_builder import SyntheticRunBuilder
from seo_agents.agent_evaluation.evaluation_domain_models import (OUTCOME_ERROR, OUTCOME_FAILED, OUTCOME_PASSED,
                                                                  OUTCOME_SKIPPED, SEVERITY_CRITICAL, SEVERITY_INFO,
                                                                  SEVERITY_WARNING, EvaluationCategory)
from seo_agents.agent_evaluation.evaluation_settings import EvaluationSettings
from seo_agents.agent_evaluation.trajectory_evaluators import TRAJECTORY_EVALUATOR_CLASSES
from seo_agents.agent_evaluation.trajectory_evaluators.error_message_scan_evaluator import ErrorMessageScanEvaluator
from seo_agents.agent_evaluation.trajectory_evaluators.evaluator_helpers import (AGENT_PIPELINE_STEP_NAMES,
                                                                                 agent_wall_clock_seconds,
                                                                                 events_by_process)
from seo_agents.agent_evaluation.trajectory_evaluators.model_answer_rejection_rate_evaluator import (
    ModelAnswerRejectionRateEvaluator)
from seo_agents.agent_evaluation.trajectory_evaluators.model_call_health_evaluator import ModelCallHealthEvaluator
from seo_agents.agent_evaluation.trajectory_evaluators.model_cost_budget_evaluator import ModelCostBudgetEvaluator
from seo_agents.agent_evaluation.trajectory_evaluators.optional_step_failures_evaluator import (
    OptionalStepFailuresEvaluator)
from seo_agents.agent_evaluation.trajectory_evaluators.pipeline_step_completion_evaluator import (
    PipelineStepCompletionEvaluator)
from seo_agents.agent_evaluation.trajectory_evaluators.pipeline_step_order_evaluator import PipelineStepOrderEvaluator
from seo_agents.agent_evaluation.trajectory_evaluators.provider_error_incidence_evaluator import (
    ProviderErrorIncidenceEvaluator)
from seo_agents.agent_evaluation.trajectory_evaluators.repeated_tool_call_loop_evaluator import (
    RepeatedToolCallLoopEvaluator)
from seo_agents.agent_evaluation.trajectory_evaluators.run_duration_budget_evaluator import RunDurationBudgetEvaluator
from seo_agents.agent_evaluation.trajectory_evaluators.run_log_integrity_evaluator import RunLogIntegrityEvaluator
from seo_agents.agent_evaluation.trajectory_evaluators.secret_leak_scan_evaluator import SecretLeakScanEvaluator
from seo_agents.agent_evaluation.trajectory_evaluators.tool_call_failure_rate_evaluator import (
    ToolCallFailureRateEvaluator)
from seo_agents.agent_evaluation.trajectory_evaluators.tool_registry_conformance_evaluator import (
    ToolRegistryConformanceEvaluator)
from seo_agents.agent_evaluation.trajectory_evaluators.workflow_node_completion_evaluator import (
    WorkflowNodeCompletionEvaluator)
from seo_agents.shared.observability.agent_run_event import (EVENT_FINISHED, STATUS_ERROR, STATUS_OK, STATUS_SKIPPED,
                                                             PointKind, SpanKind)
from seo_agents.shared.observability.secret_redactor import SecretRedactor

SETTINGS = EvaluationSettings()     # the documented defaults, whatever the environment of the test run holds
PIPELINE_STEP_EVALUATOR_NAMES = {'pipeline_step_completion', 'pipeline_step_order', 'optional_step_failures'}
# Built at run time so no file of the repository holds something shaped like a real token.
FAKE_GITHUB_TOKEN = 'ghp_' + 'A1b2C3d4' * 5


def evaluate(evaluator_class, run, **changed_settings):
    return evaluator_class(settings=replace(SETTINGS, **changed_settings)).evaluate_safely(run)


def healthy_builder():
    return SyntheticRunBuilder.healthy_pipeline_builder()


def pipeline_builder(steps=AGENT_PIPELINE_STEP_NAMES, *, failed=(), seconds=None, inside=None):
    """A run with the given steps in the given order. failed: step names that finish with status error;
    seconds: {step: duration}; inside: {step: function(builder)} adding what happens inside a step."""
    builder = SyntheticRunBuilder()
    with builder.open_span(SpanKind.RUN, 'seo-pipeline', attributes={'phase': 'analyze'}):
        for name in steps:
            status = STATUS_ERROR if name in failed else STATUS_OK
            error = name + ': ValueError: broken' if name in failed else None
            with builder.pipeline_step(name, status=status, error=error, duration_seconds=(seconds or {}).get(name, 1.0)):
                if inside and name in inside:
                    inside[name](builder)
    return builder


def crashed_builder():
    """clone and install finished; explore started a node and a tool call, then the process died."""
    builder = SyntheticRunBuilder()
    builder.start_span(SpanKind.RUN, 'seo-pipeline', attributes={'phase': 'analyze'})
    with builder.pipeline_step('clone'):
        builder.message('analysed commit: ' + 'a' * 40)
    with builder.pipeline_step('install'):
        pass
    step_id = builder.start_span(SpanKind.PIPELINE_STEP, 'explore', attributes={'label': '3/8 explore', 'optional': False})
    node_id = builder.start_span(SpanKind.WORKFLOW_NODE, 'site_model.acquire', parent_span_id=step_id,
                                 attributes={'workflow': 'site_model', 'node': 'acquire', 'agent_key': 'site_model.acquire'})
    builder.start_span(SpanKind.TOOL_CALL, 'repository_snapshot.capture', parent_span_id=node_id,
                       attributes={'tool': 'repository_snapshot', 'method': 'capture'})
    return builder


def single_stage_cli_builder():
    """`python -m seo_agents.keyword_research ...`: nodes, tools and models, and no pipeline step at all."""
    builder = SyntheticRunBuilder(run_id='cli-run')
    with builder.open_span(SpanKind.RUN, 'keyword_research cli', attributes={'phase': 'cli'}):
        with builder.workflow_node('keyword_research', 'load'):
            builder.tool_call('page_brief_selector', 'select', input={'pages': 3})
        with builder.workflow_node('keyword_research', 'research_loop'):
            builder.model_call('keyword_research:keyword-ideation')
        builder.message('keyword research output: /tmp/out')
    return builder


def messages_only_run():
    builder = SyntheticRunBuilder()
    builder.message('one line')
    builder.message('another line')
    return builder.build()


def with_evaluation_step(builder, inside=None):
    """Append the 'evaluate' step the way it looks when the run is evaluated AGAIN later: finished, with its own
    model calls and log lines."""
    with builder.pipeline_step('evaluate'):
        if inside:
            inside(builder)
    return builder


def severities(result):
    return [finding.severity for finding in result.findings]


class EveryTrajectoryEvaluatorTest(unittest.TestCase):
    """Rules that hold for all of them."""

    def results(self, run):
        return {cls.name: evaluate(cls, run) for cls in TRAJECTORY_EVALUATOR_CLASSES}

    def test_every_evaluator_is_fully_described_and_uniquely_named(self):
        categories = {value for key, value in vars(EvaluationCategory).items() if not key.startswith('_')}
        names = [cls.name for cls in TRAJECTORY_EVALUATOR_CLASSES]
        self.assertEqual(len(names), len(set(names)))
        self.assertGreaterEqual(len(names), 15)
        for cls in TRAJECTORY_EVALUATOR_CLASSES:
            with self.subTest(cls.name):
                self.assertRegex(cls.name, r'^[a-z][a-z0-9_]+$')
                self.assertIn(cls.category, categories)
                self.assertGreater(len(cls.description), 30)

    def test_healthy_run_passes_every_evaluator_with_full_score(self):
        for name, result in self.results(SyntheticRunBuilder.healthy_pipeline_run()).items():
            with self.subTest(name):
                self.assertEqual((result.outcome, result.score), (OUTCOME_PASSED, 1.0), result.summary)

    def test_empty_log_fails_log_integrity_and_skips_everything_else(self):
        for name, result in self.results(AgentRunRecord([])).items():
            with self.subTest(name):
                expected = OUTCOME_FAILED if name == 'run_log_integrity' else OUTCOME_SKIPPED
                self.assertEqual(result.outcome, expected, result.summary)

    def test_single_stage_cli_run_skips_the_pipeline_step_evaluators_and_passes_the_rest(self):
        for name, result in self.results(single_stage_cli_builder().build()).items():
            with self.subTest(name):
                expected = OUTCOME_SKIPPED if name in PIPELINE_STEP_EVALUATOR_NAMES else OUTCOME_PASSED
                self.assertEqual(result.outcome, expected, result.summary)
                if expected == OUTCOME_SKIPPED:
                    self.assertIn('no pipeline steps', result.summary)

    def test_log_with_only_messages_never_crashes_an_evaluator(self):
        for name, result in self.results(messages_only_run()).items():
            with self.subTest(name):
                self.assertIn(result.outcome, (OUTCOME_PASSED, OUTCOME_SKIPPED), result.summary)

    def test_crashed_run_never_crashes_an_evaluator_and_every_failure_explains_itself(self):
        results = self.results(crashed_builder().build())
        for name, result in results.items():
            with self.subTest(name):
                self.assertNotEqual(result.outcome, OUTCOME_ERROR, result.summary)
                if result.outcome == OUTCOME_FAILED:
                    self.assertTrue(result.findings)
                    self.assertTrue(result.suggestions)
                    self.assertLess(result.score, 1.0)
        failed = {name for name, result in results.items() if result.outcome == OUTCOME_FAILED}
        self.assertEqual(failed, {'run_log_integrity', 'pipeline_step_completion', 'workflow_node_completion'})

    def test_results_are_json_serialisable(self):
        for run in (crashed_builder().build(), SyntheticRunBuilder.healthy_pipeline_run()):
            for name, result in self.results(run).items():
                with self.subTest(name):
                    json.dumps(result.to_json_dict())

    def test_a_finished_evaluation_step_in_the_log_does_not_change_any_verdict(self):
        """Evaluating a run a second time: the judge's failed model call, its cost and the evaluation's own
        'failed evaluators' line are in the log now, and must not be held against the agent."""
        def what_the_first_evaluation_logged(builder):
            builder.model_call('judge:trajectory-quality', status=STATUS_ERROR, error='TimeoutError: slow', cost_usd=99.0)
            builder.tool_call('not_a_registered_tool', 'call', status=STATUS_ERROR, error='boom')
            builder.validation_rejected('judge', 'rubric', attempt=3)
            builder.point(PointKind.PROVIDER_ERROR, 'judge', attributes={'error_kind': 'auth'})
            builder.message('evaluation: failed evaluators: tool_call_failure_rate')
            builder.message('Traceback (most recent call last)')
        run = with_evaluation_step(healthy_builder(), what_the_first_evaluation_logged).build(pipeline_state={'errors': []})
        for name, result in self.results(run).items():
            with self.subTest(name):
                self.assertEqual((result.outcome, result.score), (OUTCOME_PASSED, 1.0), result.summary)


class PipelineStepCompletionTest(unittest.TestCase):
    def test_failed_optional_step_fails_with_a_small_penalty_and_a_warning(self):
        result = evaluate(PipelineStepCompletionEvaluator, pipeline_builder(failed=('keywords',)).build())
        self.assertEqual(result.outcome, OUTCOME_FAILED)
        self.assertEqual(result.score, round(5.0 / 5.5, 3))
        self.assertEqual(severities(result), [SEVERITY_WARNING])
        self.assertIn('keywords (failed)', result.summary)
        self.assertIn('ValueError: broken', result.findings[0].evidence['error'])

    def test_failed_required_step_is_critical_and_costs_more(self):
        result = evaluate(PipelineStepCompletionEvaluator, pipeline_builder(failed=('explore',)).build())
        self.assertEqual(result.score, round(4.5 / 5.5, 3))
        self.assertEqual(severities(result), [SEVERITY_CRITICAL])

    def test_crash_midway_lists_the_unfinished_step_and_the_steps_that_never_started(self):
        result = evaluate(PipelineStepCompletionEvaluator, crashed_builder().build())
        self.assertEqual(result.details['step_states'],
                         {'clone': 'completed', 'install': 'completed', 'explore': 'never finished',
                          'keywords': 'never started', 'onpage': 'never started', 'offpage': 'never started',
                          'bundle': 'never started'})
        self.assertEqual(result.score, round(2.0 / 5.5, 3))
        self.assertEqual(len(result.suggestions), 2)    # one for 'never finished', one for 'never started'

    def test_a_skipped_step_counts_as_completed(self):
        builder = SyntheticRunBuilder()
        for name in AGENT_PIPELINE_STEP_NAMES:
            builder.span(SpanKind.PIPELINE_STEP, name, status=STATUS_SKIPPED if name == 'install' else STATUS_OK)
        self.assertEqual(evaluate(PipelineStepCompletionEvaluator, builder.build()).outcome, OUTCOME_PASSED)

    def test_a_step_that_ran_twice_is_judged_by_its_last_run(self):
        builder = pipeline_builder(failed=('keywords',))
        with builder.pipeline_step('keywords'):
            pass
        self.assertEqual(evaluate(PipelineStepCompletionEvaluator, builder.build()).outcome, OUTCOME_PASSED)

    def test_the_running_evaluate_step_is_not_expected_to_be_finished(self):
        builder = healthy_builder()
        builder.start_span(SpanKind.PIPELINE_STEP, 'evaluate')
        result = evaluate(PipelineStepCompletionEvaluator, builder.build())
        self.assertEqual(result.outcome, OUTCOME_PASSED)
        self.assertNotIn('evaluate', result.details['step_states'])


class PipelineStepOrderTest(unittest.TestCase):
    def test_steps_out_of_order(self):
        order = ('clone', 'explore', 'install', 'keywords', 'onpage', 'offpage', 'bundle')
        result = evaluate(PipelineStepOrderEvaluator, pipeline_builder(order).build())
        self.assertEqual(result.outcome, OUTCOME_FAILED)
        self.assertEqual([finding.message for finding in result.findings],
                         ['step install started after explore, which comes later in the pipeline'])
        self.assertEqual(result.score, round(1 - 1 / 7, 3))
        self.assertTrue(result.suggestions)

    def test_step_that_ran_twice_is_reported_once(self):
        builder = healthy_builder()
        with builder.pipeline_step('keywords'):
            pass
        result = evaluate(PipelineStepOrderEvaluator, builder.build())
        self.assertEqual([finding.message for finding in result.findings], ['step keywords ran 2 times'])

    def test_step_started_before_the_previous_one_finished(self):
        builder = SyntheticRunBuilder()
        with builder.pipeline_step('clone'):
            with builder.pipeline_step('install'):
                pass
        result = evaluate(PipelineStepOrderEvaluator, builder.build())
        self.assertEqual([finding.message for finding in result.findings],
                         ['step install started before step clone finished'])

    def test_step_after_one_that_never_finished_and_unknown_step_name(self):
        builder = SyntheticRunBuilder()
        builder.start_span(SpanKind.PIPELINE_STEP, 'clone')
        builder.span(SpanKind.PIPELINE_STEP, 'install')
        builder.span(SpanKind.PIPELINE_STEP, 'deploy')
        messages = [finding.message for finding in evaluate(PipelineStepOrderEvaluator, builder.build()).findings]
        self.assertEqual(messages, ['step deploy is not a step of the pipeline',
                                    'step install started before step clone finished'])

    def test_partial_run_in_order_passes(self):
        self.assertEqual(evaluate(PipelineStepOrderEvaluator, crashed_builder().build()).outcome, OUTCOME_PASSED)


class OptionalStepFailuresTest(unittest.TestCase):
    ERROR = 'keywords: ValueError: no provider configured'

    def test_one_failure_recorded_in_three_places_is_one_finding(self):
        builder = pipeline_builder(failed=('keywords',))
        builder.point(PointKind.STEP_ERROR, 'keywords', message=self.ERROR, attributes={'error': self.ERROR})
        run = builder.build(pipeline_state={'errors': [self.ERROR]})
        result = evaluate(OptionalStepFailuresEvaluator, run)
        self.assertEqual(result.outcome, OUTCOME_FAILED)
        self.assertEqual(result.score, round(2 / 3, 3))
        self.assertEqual(result.details['degraded_steps'], ['keywords'])
        self.assertEqual(result.findings[0].evidence,
                         {'step': 'keywords', 'errors': ['ValueError: no provider configured', 'ValueError: broken']})
        self.assertIn('keywords', result.suggestions[0])

    def test_pipeline_state_errors_alone_are_enough(self):
        run = AgentRunRecord([], pipeline_state={'errors': ['onpage: KeyError: x', 'offpage: TimeoutError: y']})
        result = evaluate(OptionalStepFailuresEvaluator, run)
        self.assertEqual((result.outcome, result.score), (OUTCOME_FAILED, round(1 / 3, 3)))
        self.assertEqual(result.details['degraded_steps'], ['offpage', 'onpage'])

    def test_error_without_a_step_label_and_a_failed_evaluation_step(self):
        run = healthy_builder().build(pipeline_state={'errors': ['something odd happened', 'evaluate: ValueError: x']})
        result = evaluate(OptionalStepFailuresEvaluator, run)
        self.assertEqual(result.details['degraded_steps'], ['unknown step'])

    def test_failed_required_step_is_not_an_optional_step_failure(self):
        result = evaluate(OptionalStepFailuresEvaluator, pipeline_builder(failed=('explore',)).build())
        self.assertEqual(result.outcome, OUTCOME_PASSED)


class RunDurationBudgetTest(unittest.TestCase):
    def test_step_over_budget_names_the_slowest_spans_inside_it(self):
        def slow_work(builder):
            builder.tool_call('page_renderer', 'render', duration_seconds=30.0)
            builder.model_call('gap:topic-intent', duration_seconds=5.0)
        run = pipeline_builder(seconds={'explore': 40.0}, inside={'explore': slow_work}).build()
        result = evaluate(RunDurationBudgetEvaluator, run, max_step_seconds=10.0)
        self.assertEqual((result.outcome, result.score), (OUTCOME_FAILED, 0.25))
        self.assertEqual(result.details['slowest_step'], 'explore')
        self.assertEqual(result.findings[0].evidence['slowest_spans'][0],
                         {'kind': 'tool_call', 'name': 'page_renderer.render', 'seconds': 30.0})
        self.assertIn('page_renderer.render 30.0s', result.suggestions[0])

    def test_run_over_budget(self):
        result = evaluate(RunDurationBudgetEvaluator, healthy_builder().build(), max_run_seconds=5.0)
        self.assertEqual(result.outcome, OUTCOME_FAILED)
        self.assertEqual(result.score, round(5.0 / result.details['run_seconds'], 3))
        self.assertIn('the run took', result.findings[0].message)

    def test_span_without_a_duration_is_timed_by_its_timestamps(self):
        builder = SyntheticRunBuilder(seconds_between_events=20.0)
        span_id = builder.start_span(SpanKind.PIPELINE_STEP, 'clone')
        builder.emit(EVENT_FINISHED, SpanKind.PIPELINE_STEP, 'clone', span_id=span_id, status=STATUS_OK)
        result = evaluate(RunDurationBudgetEvaluator, builder.build(), max_step_seconds=10.0)
        self.assertEqual(result.details['step_seconds'], {'clone': 20.0})
        self.assertEqual((result.outcome, result.score), (OUTCOME_FAILED, 0.5))

    def test_unfinished_step_is_noted_and_not_timed(self):
        result = evaluate(RunDurationBudgetEvaluator, crashed_builder().build())
        self.assertEqual(result.outcome, OUTCOME_PASSED)
        self.assertEqual([finding.evidence for finding in result.findings], [{'steps': ['explore']}])

    def test_gap_between_two_processes_and_evaluation_time_are_not_run_time(self):
        first = healthy_builder()
        days_later = SyntheticRunBuilder(started_at=datetime(2026, 1, 9, tzinfo=timezone.utc))
        days_later.span_counter = 1000
        with days_later.open_span(SpanKind.RUN, 'seo-pipeline', attributes={'phase': 'publish'}):
            days_later.message('published')
        with_evaluation_step(days_later, lambda builder: builder.model_call('judge:x', duration_seconds=5000.0))
        run = AgentRunRecord(first.events + days_later.events)
        self.assertEqual(len(events_by_process(run.events)), 2)
        self.assertLess(agent_wall_clock_seconds(run), 30.0)
        self.assertGreater(run.wall_clock_seconds(), 86400.0)
        self.assertEqual(evaluate(RunDurationBudgetEvaluator, run).outcome, OUTCOME_PASSED)


class WorkflowNodeCompletionTest(unittest.TestCase):
    def test_failed_and_unfinished_nodes(self):
        def nodes(builder):
            with builder.workflow_node('keyword_research', 'load'):
                pass
            with builder.workflow_node('keyword_research', 'research_loop', status=STATUS_ERROR, error='KeyError: page'):
                pass
            builder.start_span(SpanKind.WORKFLOW_NODE, 'keyword_research.write')
        result = evaluate(WorkflowNodeCompletionEvaluator, pipeline_builder(('keywords',), inside={'keywords': nodes}).build())
        self.assertEqual((result.outcome, result.score), (OUTCOME_FAILED, round(1 / 3, 3)))
        self.assertEqual([finding.message for finding in result.findings],
                         ['node keyword_research.research_loop failed', 'node keyword_research.write never finished'])
        self.assertEqual(result.details['problem_nodes_by_stage'], {'keywords': 2})
        self.assertEqual(len(result.suggestions), 2)

    def test_stage_that_finished_ok_without_any_node_is_flagged(self):
        def one_node(builder):
            with builder.workflow_node('keyword_research', 'load'):
                pass
        run = pipeline_builder(inside={'keywords': one_node}).build()
        result = evaluate(WorkflowNodeCompletionEvaluator, run)
        self.assertEqual(result.outcome, OUTCOME_FAILED)
        self.assertEqual(result.details['silent_stages'], ['explore', 'onpage', 'offpage'])
        self.assertEqual(result.score, round(1 / 4, 3))
        self.assertIn('logged_workflow_node', result.suggestions[0])

    def test_failed_stage_without_nodes_is_not_a_silent_stage(self):
        def one_node(builder):
            with builder.workflow_node('codebase_exploration', 'routes', agent_key='routes'):
                pass
        run = pipeline_builder(('clone', 'explore', 'keywords'), failed=('keywords',), inside={'explore': one_node}).build()
        self.assertEqual(evaluate(WorkflowNodeCompletionEvaluator, run).outcome, OUTCOME_PASSED)

    def test_run_without_node_spans_is_skipped(self):
        result = evaluate(WorkflowNodeCompletionEvaluator, pipeline_builder().build())
        self.assertEqual(result.outcome, OUTCOME_SKIPPED)


class ToolRegistryConformanceTest(unittest.TestCase):
    def run_with_calls(self, add_calls):
        return pipeline_builder(('keywords',), inside={'keywords': add_calls}).build()

    def test_unknown_tool_undeclared_tool_and_unknown_agent_key(self):
        def calls(builder):
            with builder.workflow_node('keyword_research', 'load'):
                builder.tool_call('page_brief_selector', 'select')                    # declared for the node
                builder.tool_call('article_publisher', 'publish')                     # real tool, not this node's
                builder.tool_call('article_publisher', 'publish')
                builder.tool_call('made_up_tool', 'run')                              # not in TOOL_CLASSES
            builder.tool_call('page_brief_selector', 'select', agent_key='keyword_research.imaginary_node')
        result = evaluate(ToolRegistryConformanceEvaluator, self.run_with_calls(calls))
        self.assertEqual((result.outcome, result.score), (OUTCOME_FAILED, 0.2))
        self.assertEqual([finding.evidence for finding in result.findings], [
            {'problem': 'undeclared tool', 'tool': 'article_publisher', 'agent_key': 'keyword_research.load', 'calls': 2},
            {'problem': 'unknown tool', 'tool': 'made_up_tool', 'agent_key': 'keyword_research.load', 'calls': 1},
            {'problem': 'unknown agent_key', 'tool': 'page_brief_selector',
             'agent_key': 'keyword_research.imaginary_node', 'calls': 1}])
        self.assertEqual(len(result.suggestions), 3)

    def test_agent_key_is_taken_from_the_enclosing_node_through_nested_spans(self):
        def calls(builder):
            with builder.workflow_node('keyword_research', 'write'):
                with builder.open_span(SpanKind.OPERATION, 'writing files'):
                    builder.tool_call('keyword_data_aggregator', 'enrich')
        result = evaluate(ToolRegistryConformanceEvaluator, self.run_with_calls(calls))
        self.assertEqual(result.findings[0].evidence['agent_key'], 'keyword_research.write')

    def test_tool_used_by_another_tool_is_not_held_against_the_node(self):
        def calls(builder):
            with builder.workflow_node('onpage', 'page_plan'):
                with builder.open_span(SpanKind.TOOL_CALL, 'content_writer.write',
                                       attributes={'tool': 'content_writer', 'method': 'write'}):
                    builder.tool_call('chat_model_factory', 'create', agent_key='onpage.page_plan')   # a real tool
                    builder.tool_call('made_up_tool', 'run', agent_key='onpage.page_plan')            # still unknown
        result = evaluate(ToolRegistryConformanceEvaluator, self.run_with_calls(calls))
        self.assertEqual([finding.evidence for finding in result.findings],
                         [{'problem': 'unknown tool', 'tool': 'made_up_tool', 'agent_key': None, 'calls': 1}])

    def test_call_outside_any_node_is_only_checked_against_the_tool_list(self):
        result = evaluate(ToolRegistryConformanceEvaluator,
                          self.run_with_calls(lambda builder: builder.tool_call('article_publisher', 'publish')))
        self.assertEqual(result.outcome, OUTCOME_PASSED)

    def test_tool_name_falls_back_to_the_span_name_and_the_registry_can_be_injected(self):
        builder = SyntheticRunBuilder()
        builder.span(SpanKind.TOOL_CALL, 'search.query', attributes={'agent_key': 'researcher'})
        builder.span(SpanKind.TOOL_CALL, 'calculator.add', attributes={'agent_key': 'researcher'})
        evaluator = ToolRegistryConformanceEvaluator(settings=SETTINGS, tool_classes={'search': 'm:S', 'calculator': 'm:C'},
                                                     agent_tools={'researcher': ('search',)})
        result = evaluator.evaluate_safely(builder.build())
        self.assertEqual([finding.message for finding in result.findings], ['undeclared tool: calculator called by researcher'])


class ToolCallFailureRateTest(unittest.TestCase):
    @staticmethod
    def run_with(failed_calls, ok_calls, suppressed=0):
        def calls(builder):
            for number in range(failed_calls):
                builder.tool_call('public_web_page_client', 'fetch', status=STATUS_ERROR,
                                  error='TimeoutError: page ' + str(number))
            for _ in range(ok_calls):
                builder.tool_call('keyword_data_aggregator', 'enrich')
            if suppressed:
                builder.point(PointKind.TOOL_CALLS_SUPPRESSED, 'keyword_data_aggregator.enrich',
                              attributes={'tool': 'keyword_data_aggregator', 'method': 'enrich',
                                          'suppressed_calls': suppressed})
        return pipeline_builder(('keywords',), inside={'keywords': calls}).build()

    def test_failures_within_the_allowed_rate_pass_and_are_still_listed(self):
        result = evaluate(ToolCallFailureRateEvaluator, self.run_with(1, 19))
        self.assertEqual((result.outcome, result.score), (OUTCOME_PASSED, 0.95))
        self.assertEqual(severities(result), [SEVERITY_INFO])
        self.assertEqual(result.findings[0].evidence['first_error'], 'TimeoutError: page 0')

    def test_failures_over_the_allowed_rate_fail_and_name_the_worst_tool(self):
        result = evaluate(ToolCallFailureRateEvaluator, self.run_with(3, 7))
        self.assertEqual((result.outcome, result.score), (OUTCOME_FAILED, 0.7))
        self.assertEqual(result.findings[0].evidence['failed_calls'], 3)
        self.assertIn('public_web_page_client.fetch fails most often', result.suggestions[0])
        self.assertEqual(evaluate(ToolCallFailureRateEvaluator, self.run_with(3, 7), max_tool_error_rate=0.5).outcome,
                         OUTCOME_PASSED)

    def test_suppressed_calls_are_mentioned_and_not_counted(self):
        result = evaluate(ToolCallFailureRateEvaluator, self.run_with(0, 4, suppressed=120))
        self.assertEqual(result.details['calls_not_logged_individually'], 120)
        self.assertEqual(result.details['tool_calls'], 4)
        self.assertIn('120 more calls', result.summary)


class RepeatedToolCallLoopTest(unittest.TestCase):
    @staticmethod
    def run_with(add_calls):
        return pipeline_builder(('keywords',), inside={'keywords': add_calls}).build()

    def test_same_call_seven_times_in_one_node_is_a_loop(self):
        def calls(builder):
            with builder.workflow_node('keyword_research', 'research_loop'):
                for _ in range(7):
                    builder.tool_call('keyword_data_aggregator', 'enrich', input={'keywords': ['seo'], 'market': 'US'})
                builder.tool_call('keyword_data_aggregator', 'enrich', input={'keywords': ['other']})
        result = evaluate(RepeatedToolCallLoopEvaluator, self.run_with(calls))
        self.assertEqual((result.outcome, result.score), (OUTCOME_FAILED, 0.75))     # 2 of 8 calls beyond the limit
        self.assertEqual(result.findings[0].evidence['calls'], 7)
        self.assertEqual(result.findings[0].evidence['parent'], 'workflow_node keyword_research.research_loop')
        self.assertIn('keyword_research.research_loop', result.suggestions[0])
        self.assertEqual(evaluate(RepeatedToolCallLoopEvaluator, self.run_with(calls), max_repeated_tool_calls=7).outcome,
                         OUTCOME_PASSED)

    def test_same_call_in_different_nodes_or_with_different_input_is_not_a_loop(self):
        def calls(builder):
            for node in ('load', 'research_loop', 'map', 'write'):
                with builder.workflow_node('keyword_research', node):
                    builder.tool_call('keyword_data_aggregator', 'enrich', input={'keywords': ['seo']})
                    builder.tool_call('keyword_data_aggregator', 'enrich', input={'keywords': ['seo']})
                    for number in range(6):
                        builder.tool_call('keyword_data_aggregator', 'enrich', input={'keywords': [str(number)]})
        self.assertEqual(evaluate(RepeatedToolCallLoopEvaluator, self.run_with(calls)).outcome, OUTCOME_PASSED)

    def test_calls_without_a_logged_input_cannot_be_compared(self):
        def calls(builder):
            for _ in range(9):
                builder.tool_call('keyword_data_aggregator', 'enrich')
        result = evaluate(RepeatedToolCallLoopEvaluator, self.run_with(calls))
        self.assertEqual(result.outcome, OUTCOME_PASSED)
        self.assertEqual(result.details['calls_without_logged_input'], 9)


class ModelCallHealthTest(unittest.TestCase):
    @staticmethod
    def run_with(add_calls, healthy_calls=0):
        def calls(builder):
            add_calls(builder)
            for _ in range(healthy_calls):
                builder.model_call('onpage:page-plan')
        return pipeline_builder(('onpage',), inside={'onpage': calls}).build()

    def test_each_kind_of_unhealthy_call_is_recognised(self):
        def calls(builder):
            builder.model_call('a:failed', status=STATUS_ERROR, error='RateLimitError: 429')
            builder.model_call('b:truncated', finish_reason='length')
            builder.model_call('c:empty', completion='')
            builder.model_call('d:no-tokens', output_tokens=0)
            builder.start_span(SpanKind.MODEL_CALL, 'e:hanging', attributes={'model': 'test/model'})
            builder.model_call('f:tool-turn', completion='', output_tokens=0, finish_reason='tool_calls')   # healthy
            builder.model_call('g:answer-not-logged', completion=None)             # SEO_RUN_LOG_PROMPTS=0: healthy
            builder.model_call('h:no-usage-reported', input_tokens=0, output_tokens=0)                      # healthy
        result = evaluate(ModelCallHealthEvaluator, self.run_with(calls))
        self.assertEqual(result.outcome, OUTCOME_FAILED)
        self.assertEqual(result.details['unhealthy_by_reason'],
                         {'failed': 1, 'truncated': 1, 'empty output': 1, 'no output tokens': 1, 'never finished': 1})
        self.assertEqual(result.score, round(1 - 5 / 8, 3))
        self.assertEqual(len(result.suggestions), 5)
        failed = next(finding for finding in result.findings if finding.evidence['reason'] == 'failed')
        self.assertEqual(failed.evidence, {'label': 'a:failed', 'reason': 'failed', 'calls': 1,
                                           'first_error': 'RateLimitError: 429'})

    def test_one_truncated_call_in_twenty_passes_with_a_note(self):
        result = evaluate(ModelCallHealthEvaluator,
                          self.run_with(lambda builder: builder.model_call('onpage:advice', finish_reason='length'), 19))
        self.assertEqual((result.outcome, result.score), (OUTCOME_PASSED, 0.95))
        self.assertEqual(severities(result), [SEVERITY_INFO])
        self.assertEqual(evaluate(ModelCallHealthEvaluator, self.run_with(
            lambda builder: builder.model_call('onpage:advice', finish_reason='length'), 19),
            max_model_error_rate=0.0).outcome, OUTCOME_FAILED)


class ModelAnswerRejectionRateTest(unittest.TestCase):
    @staticmethod
    def run_with(model_calls, add_rejections):
        def calls(builder):
            for _ in range(model_calls):
                builder.model_call('onpage:page-plan')
            add_rejections(builder)
        return pipeline_builder(('onpage',), inside={'onpage': calls}).build()

    def test_too_many_rejections_fail_and_name_the_worst_skill(self):
        def rejections(builder):
            builder.validation_rejected('onpage', 'page-plan', attempt=1, feedback='title longer than 60 characters')
            builder.validation_rejected('onpage', 'page-plan', attempt=2)
            builder.validation_rejected('onpage', 'intent', attempt=1)
        result = evaluate(ModelAnswerRejectionRateEvaluator, self.run_with(6, rejections))
        self.assertEqual((result.outcome, result.score), (OUTCOME_FAILED, 0.5))
        self.assertEqual(result.details['rejections_by_skill'], {'onpage:page-plan': 2, 'onpage:intent': 1})
        self.assertIn('onpage:page-plan', result.suggestions[0])
        self.assertIn('title longer than 60 characters', result.suggestions[0])

    def test_last_attempt_and_escalated_tier_are_flagged_without_failing(self):
        def rejections(builder):
            builder.validation_rejected('onpage', 'page-plan', attempt=2, tier='small')
            builder.validation_rejected('onpage', 'page-plan', attempt=3, tier='mid')
            builder.validation_rejected('onpage', 'intent', attempt=1, tier='small')
        result = evaluate(ModelAnswerRejectionRateEvaluator, self.run_with(20, rejections))
        self.assertEqual((result.outcome, result.score), (OUTCOME_PASSED, 0.85))
        self.assertEqual(result.findings[0].message, 'onpage:page-plan: 2 rejected answers; needed the last attempt '
                                                     '(attempt 3); escalated tier (small -> mid)')
        self.assertEqual(severities(result), [SEVERITY_WARNING, SEVERITY_INFO])

    def test_rejections_in_a_log_without_model_calls_cannot_exceed_one_hundred_percent(self):
        builder = SyntheticRunBuilder()
        builder.validation_rejected('onpage', 'page-plan')
        builder.validation_rejected('onpage', 'page-plan')
        result = evaluate(ModelAnswerRejectionRateEvaluator, builder.build())
        self.assertEqual((result.outcome, result.score), (OUTCOME_FAILED, 0.0))


class ProviderErrorIncidenceTest(unittest.TestCase):
    @staticmethod
    def run_with(model_calls, error_kinds):
        def calls(builder):
            for _ in range(model_calls):
                builder.model_call('onpage:page-plan')
            for attempt, kind in enumerate(error_kinds, start=1):
                builder.point(PointKind.PROVIDER_ERROR, 'onpage:page-plan', message='HTTP error',
                              attributes={'error_kind': kind, 'attempt': attempt})
        return pipeline_builder(('onpage',), inside={'onpage': calls}).build()

    def test_one_auth_error_is_critical_and_scores_zero(self):
        result = evaluate(ProviderErrorIncidenceEvaluator, self.run_with(50, ['auth']))
        self.assertEqual((result.outcome, result.score), (OUTCOME_FAILED, 0.0))
        self.assertEqual(severities(result), [SEVERITY_CRITICAL])
        self.assertIn('OPENROUTER_API_KEY', result.suggestions[0])

    def test_a_few_retried_transport_errors_pass_with_a_note(self):
        result = evaluate(ProviderErrorIncidenceEvaluator, self.run_with(20, ['transport', 'transport']))
        self.assertEqual((result.outcome, result.score), (OUTCOME_PASSED, 0.9))
        self.assertEqual(result.findings[0].evidence['highest_attempt'], 2)
        self.assertEqual(severities(result), [SEVERITY_INFO])

    def test_many_transport_errors_fail(self):
        result = evaluate(ProviderErrorIncidenceEvaluator, self.run_with(4, ['transport', 'transport', None]))
        self.assertEqual((result.outcome, result.score), (OUTCOME_FAILED, 0.25))
        self.assertEqual(result.details['transport_errors'], 3)     # an unknown error_kind counts as transport


class ModelCostBudgetTest(unittest.TestCase):
    @staticmethod
    def run_with(add_calls):
        return pipeline_builder(('onpage',), inside={'onpage': add_calls}).build()

    def test_cost_over_budget_names_the_most_expensive_label(self):
        def calls(builder):
            builder.model_call('onpage:articles', model='big/model', cost_usd=3.0)
            builder.model_call('onpage:page-plan', model='small/model', cost_usd=1.0, input_tokens=1000,
                               cached_input_tokens=1000)
        result = evaluate(ModelCostBudgetEvaluator, self.run_with(calls))
        self.assertEqual((result.outcome, result.score), (OUTCOME_FAILED, 0.5))
        self.assertEqual(result.details['cost_by_model'], {'big/model': 3.0, 'small/model': 1.0})
        self.assertEqual(result.details['most_expensive_label'], 'onpage:articles')
        self.assertEqual(result.details['cache_hit_rate'], round(1000 / 1500, 4))
        self.assertIn('onpage:articles', result.suggestions[0])

    def test_too_many_model_calls(self):
        def calls(builder):
            for _ in range(4):
                builder.model_call('onpage:page-plan')
        result = evaluate(ModelCostBudgetEvaluator, self.run_with(calls), max_model_calls=2)
        self.assertEqual((result.outcome, result.score), (OUTCOME_FAILED, 0.5))

    def test_unknown_cost_passes_and_says_the_cost_is_unknown(self):
        result = evaluate(ModelCostBudgetEvaluator,
                          self.run_with(lambda builder: builder.model_call('onpage:page-plan', cost_usd=None)))
        self.assertEqual((result.outcome, result.score), (OUTCOME_PASSED, 1.0))
        self.assertIsNone(result.details['cost_usd'])
        self.assertIn('the cost is unknown', result.findings[0].message)
        self.assertEqual(severities(result), [SEVERITY_INFO])

    def test_partly_known_cost_is_a_lower_bound(self):
        def calls(builder):
            builder.model_call('onpage:page-plan', cost_usd=0.5)
            builder.model_call('onpage:intent', cost_usd=None)
        result = evaluate(ModelCostBudgetEvaluator, self.run_with(calls))
        self.assertEqual(result.details['cost_usd'], 0.5)
        self.assertIn('1 of 2 model calls reported no cost_usd', result.findings[0].message)


class RunLogIntegrityTest(unittest.TestCase):
    def failed_checks(self, run):
        result = evaluate(RunLogIntegrityEvaluator, run)
        return result, [finding.message for finding in result.findings]

    def test_empty_log_says_what_to_check(self):
        result = evaluate(RunLogIntegrityEvaluator, AgentRunRecord([], malformed_log_lines=2))
        self.assertEqual((result.outcome, result.score), (OUTCOME_FAILED, 0.0))
        self.assertEqual(result.summary, 'nothing was logged: is SEO_OBSERVABILITY on?')
        self.assertTrue(result.suggestions)

    def test_malformed_lines(self):
        result, messages = self.failed_checks(healthy_builder().build(malformed_log_lines=3))
        self.assertEqual(messages, ['3 log lines could not be read as JSON'])
        self.assertEqual(result.score, 0.8)

    def test_crash_leaves_spans_open(self):
        result, messages = self.failed_checks(crashed_builder().build())
        self.assertEqual(messages, ['3 spans started and never finished'])
        self.assertEqual(result.findings[0].evidence[0]['name'], 'explore')

    def test_finished_without_started_and_unknown_parent(self):
        builder = healthy_builder()
        builder.emit(EVENT_FINISHED, SpanKind.TOOL_CALL, 'page_renderer.render', span_id='never-started', status=STATUS_OK)
        builder.span(SpanKind.TOOL_CALL, 'page_renderer.render')
        builder.events[-2] = replace(builder.events[-2], parent_span_id='span-from-another-log')
        result, messages = self.failed_checks(builder.build())
        self.assertEqual(messages, ['1 span finished without a started event',
                                    '1 event point at a parent span that is not in the log'])
        self.assertEqual(result.score, 0.6)

    def test_timestamp_going_backwards_or_unreadable(self):
        builder = healthy_builder()
        builder.events[10] = replace(builder.events[10], timestamp='2020-01-01T00:00:00.000+00:00')
        builder.events[20] = replace(builder.events[20], timestamp='not a time')
        _, messages = self.failed_checks(builder.build())
        self.assertEqual(messages, ['1 event older than the event before it, 1 event without a readable timestamp'])

    def test_second_process_appended_to_the_log_may_start_earlier_on_its_own_clock(self):
        first = healthy_builder()
        second = SyntheticRunBuilder(started_at=datetime(2025, 12, 31, tzinfo=timezone.utc))
        second.span_counter = 1000
        with second.open_span(SpanKind.RUN, 'seo-pipeline', attributes={'phase': 'publish'}):
            second.message('published')
        result = evaluate(RunLogIntegrityEvaluator, AgentRunRecord(first.events + second.events))
        self.assertEqual(result.outcome, OUTCOME_PASSED)
        self.assertEqual(result.details['processes'], 2)

    def test_evaluation_that_is_running_right_now_may_have_open_spans(self):
        builder = SyntheticRunBuilder()
        run_id = builder.start_span(SpanKind.RUN, 'seo-pipeline')
        around_id = builder.start_span(SpanKind.OPERATION, 'analyze phase', parent_span_id=run_id)
        with builder.pipeline_step('clone'):
            pass
        step_id = builder.start_span(SpanKind.PIPELINE_STEP, 'evaluate', parent_span_id=around_id)
        builder.start_span(SpanKind.OPERATION, 'step 8/8 evaluate run', parent_span_id=step_id)
        builder.start_span(SpanKind.EVALUATION, 'run_log_integrity', parent_span_id=step_id)
        self.assertEqual(evaluate(RunLogIntegrityEvaluator, builder.build()).outcome, OUTCOME_PASSED)

    def test_span_left_open_around_an_evaluation_that_finished_is_a_problem(self):
        builder = SyntheticRunBuilder()
        around_id = builder.start_span(SpanKind.OPERATION, 'analyze phase')
        step_id = builder.start_span(SpanKind.PIPELINE_STEP, 'evaluate', parent_span_id=around_id)
        builder.finish_span(step_id, SpanKind.PIPELINE_STEP, 'evaluate', parent_span_id=around_id)
        _, messages = self.failed_checks(builder.build())
        self.assertEqual(messages, ['1 span started and never finished'])

    def test_log_with_only_messages_passes(self):
        self.assertEqual(evaluate(RunLogIntegrityEvaluator, messages_only_run()).outcome, OUTCOME_PASSED)


class SecretLeakScanTest(unittest.TestCase):
    def assert_secret_not_repeated(self, result, secret):
        self.assertNotIn(secret, json.dumps(result.to_json_dict()))

    def test_token_in_a_message_is_critical_and_the_report_does_not_repeat_it(self):
        builder = healthy_builder()
        builder.message('cloning with https://x-access-token:' + FAKE_GITHUB_TOKEN + '@github.com/example/site')
        result = evaluate(SecretLeakScanEvaluator, builder.build())
        self.assertEqual((result.outcome, result.score), (OUTCOME_FAILED, 0.0))
        self.assertEqual(severities(result), [SEVERITY_CRITICAL])
        evidence = result.findings[0].evidence
        self.assertEqual((evidence['sequence'], evidence['kind'], evidence['name'], evidence['field']),
                         (len(builder.events), 'message', 'log', 'message'))
        self.assertIn('x-access-token:[REDACTED]@github.com', evidence['redacted_excerpt'])
        self.assert_secret_not_repeated(result, FAKE_GITHUB_TOKEN)
        self.assertEqual(len(result.suggestions), 2)

    def test_environment_secret_inside_tool_input_model_output_error_and_attributes(self):
        secret = 'correct-horse-battery-staple'
        builder = healthy_builder()
        builder.tool_call('public_web_page_client', 'fetch', input={'headers': {'x-api-key': secret}})
        builder.model_call('onpage:page-plan', completion='the key is ' + secret)
        builder.tool_call('public_web_page_client', 'fetch', status=STATUS_ERROR, error='HTTPError: 401 for key ' + secret)
        builder.point(PointKind.PROVIDER_ERROR, 'provider', attributes={'error_kind': 'transport', 'detail': secret})
        evaluator = SecretLeakScanEvaluator(settings=SETTINGS, redactor=SecretRedactor(environment={'SERVICE_API_KEY': secret}))
        result = evaluator.evaluate_safely(builder.build())
        self.assertEqual(result.outcome, OUTCOME_FAILED)
        self.assertEqual([finding.evidence['field'] for finding in result.findings],
                         ['input', 'output', 'error', 'attributes'])
        self.assertIn('[REDACTED:SERVICE_API_KEY]', result.findings[0].evidence['redacted_excerpt'])
        self.assert_secret_not_repeated(result, secret)

    def test_text_the_logger_already_redacted_is_not_a_leak(self):
        builder = healthy_builder()
        builder.message('Authorization: [REDACTED] and key [REDACTED:OPENROUTER_API_KEY]')
        self.assertEqual(evaluate(SecretLeakScanEvaluator, builder.build()).outcome, OUTCOME_PASSED)


class ErrorMessageScanTest(unittest.TestCase):
    @staticmethod
    def run_with(*lines):
        def messages(builder):
            for line in lines:
                builder.message(line)
        return pipeline_builder(('explore',), inside={'explore': messages}).build()

    def test_traceback_always_fails(self):
        result = evaluate(ErrorMessageScanEvaluator, self.run_with('Traceback (most recent call last):', 'all good'))
        self.assertEqual((result.outcome, result.score), (OUTCOME_FAILED, 0.0))
        self.assertEqual(severities(result), [SEVERITY_CRITICAL])
        self.assertEqual(len(result.suggestions), 2)

    def test_up_to_three_distinct_warnings_pass_and_are_listed(self):
        lines = ('WARNING: render runtime step failed (timeout)', 'keyword providers: cache write failed (disk full)',
                 'dependency install failed; exploration will be source-only')
        result = evaluate(ErrorMessageScanEvaluator, self.run_with(*lines, lines[0], lines[0]))
        self.assertEqual((result.outcome, result.score), (OUTCOME_PASSED, 0.7))
        self.assertEqual(result.findings[0].evidence, {'pattern': 'warning', 'stage': 'explore', 'times_printed': 3})
        self.assertEqual(len(result.findings), 3)

    def test_four_distinct_problem_lines_fail(self):
        lines = ('routes skill unavailable: no key', 'onpage page-plan p_1: ValueError: bad JSON',
                 'request timed out', 'error: could not read sitemap')
        result = evaluate(ErrorMessageScanEvaluator, self.run_with(*lines))
        self.assertEqual((result.outcome, result.score), (OUTCOME_FAILED, 0.6))
        self.assertEqual(result.details['suspicious_lines_by_pattern'], {'failure': 3, 'exception': 1})
        self.assertTrue(result.suggestions)

    def test_harmless_lines_are_not_reported(self):
        lines = ('checks finished: 0 failed, 12 passed', 'summary errors: 0 warnings=0', 'no errors found',
                 'step failed (run continued): keywords: ValueError: x', 'model call: {"label": "x", "failed": false}',
                 'skipped: building is off (pass --build to install and build the repository)',
                 'wrote error_pages.json', 'failover target configured')
        result = evaluate(ErrorMessageScanEvaluator, self.run_with(*lines))
        self.assertEqual((result.outcome, result.findings), (OUTCOME_PASSED, []))

    def test_pattern_names(self):
        pattern_of = ErrorMessageScanEvaluator.suspicious_pattern_of
        self.assertEqual(pattern_of('0 failed, but KeyError: page'), 'exception')
        self.assertEqual(pattern_of('legacy LLM agents failed (site model kept): x'), 'failure')
        self.assertIsNone(pattern_of('bundle written'))


if __name__ == '__main__':
    unittest.main()
