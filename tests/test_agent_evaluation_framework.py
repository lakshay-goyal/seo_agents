"""The evaluation framework (agent_evaluation/): EvaluatorFactory, EvaluationRunner, RunSummaryBuilder, the report
writer, AgentEvaluationWorkflow end to end in a temp folder, and the command line called in-process.
Fake evaluators, a fake advisor and a fake score publisher stand in for the model and for Langfuse; no network."""

from contextlib import redirect_stdout
from dataclasses import replace
import io
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from seo_agents.agent_evaluation.agent_evaluation_workflow import AgentEvaluationWorkflow
from seo_agents.agent_evaluation.agent_run_record.agent_run_record import AgentRunRecord
from seo_agents.agent_evaluation.agent_run_record.agent_run_record_loader import AgentRunRecordLoader
from seo_agents.agent_evaluation.agent_run_record.synthetic_run_builder import SyntheticRunBuilder
from seo_agents.agent_evaluation.evaluation_command_line import main, parse_args, settings_from
from seo_agents.agent_evaluation.evaluation_domain_models import (METHOD_LLM_JUDGE, OUTCOME_ERROR, OUTCOME_FAILED,
                                                                  OUTCOME_PASSED, OUTCOME_SKIPPED, EvaluationCategory,
                                                                  EvaluationFinding, EvaluationReport,
                                                                  EvaluationResult)
from seo_agents.agent_evaluation.evaluation_framework.base_evaluator import BaseEvaluator
from seo_agents.agent_evaluation.evaluation_framework.evaluation_runner import EvaluationRunner
from seo_agents.agent_evaluation.evaluation_framework.evaluator_factory import (DuplicateEvaluatorNameError,
                                                                                EvaluatorFactory)
from seo_agents.agent_evaluation.evaluation_report_output.evaluation_report_markdown import EvaluationReportMarkdown
from seo_agents.agent_evaluation.evaluation_report_output.evaluation_report_writer import EvaluationReportWriter
from seo_agents.agent_evaluation.evaluation_report_output.run_summary_builder import RunSummaryBuilder
from seo_agents.agent_evaluation.evaluation_settings import EvaluationSettings
from seo_agents.agent_evaluation.trajectory_evaluators import TRAJECTORY_EVALUATOR_CLASSES
from seo_agents.shared.errors.exit_codes import EXIT_FAILURE, EXIT_INVALID_INPUT, EXIT_OK
from seo_agents.shared.observability.agent_run_event import (EVENT_FINISHED, EVENT_STARTED, STATUS_ERROR, STATUS_OK,
                                                             SpanKind)
from seo_agents.shared.observability.agent_run_log_sinks import ConsoleLogSink, InMemoryLogSink
from seo_agents.shared.observability.agent_run_logger import AgentRunLogger

SETTINGS = EvaluationSettings()     # the documented defaults, whatever the environment of the test run holds
AWKWARD_TEXT = 'a | pipe, a `backtick`\nand a second line'


# ---------------------------------------------------------------------- fake evaluators
class AlwaysPasses(BaseEvaluator):
    name = 'always_passes'
    category = EvaluationCategory.TRAJECTORY
    description = 'Passes on every run.'

    def evaluate(self, run):
        return self.passed('fine')


class AlwaysFails(BaseEvaluator):
    name = 'always_fails'
    category = EvaluationCategory.TOOL_USE
    stage = 'keywords'
    description = 'Fails on every run.'

    def evaluate(self, run):
        return self.failed(AWKWARD_TEXT, score=0.25, suggestions=['do | this\ninstead'], findings=[
            self.finding('tool | broke', evidence={'path': Path('/tmp/x'), 'names': {'only'}, 'text': AWKWARD_TEXT},
                         suggestion='fix the tool')])


class NeverApplies(BaseEvaluator):
    name = 'never_applies'
    category = EvaluationCategory.OUTPUT_QUALITY
    description = 'Is skipped on every run.'

    def not_applicable_reason(self, run):
        return 'the stage did not run'


class RaisesInside(BaseEvaluator):
    name = 'raises_inside'
    category = EvaluationCategory.MODEL_USE
    description = 'Its evaluate() raises.'

    def evaluate(self, run):
        raise RuntimeError('evaluator bug')


class RaisesEvenWhenCalledSafely:
    """Not a BaseEvaluator at all: the runner's own guard has to catch it."""
    name = 'raises_even_when_called_safely'
    category = EvaluationCategory.SAFETY

    def evaluate_safely(self, run):
        raise ValueError('badly broken')


class ReturnsSomethingElse:
    name = 'returns_something_else'

    def evaluate_safely(self, run):
        return {'outcome': 'passed'}


class FakeJudgeEvaluator(BaseEvaluator):
    name = 'fake_judge_evaluator'
    category = EvaluationCategory.OUTPUT_QUALITY
    method = METHOD_LLM_JUDGE
    description = 'Asks the judge.'

    def __init__(self, judge=None, settings=None):
        super().__init__(settings)
        self.judge = judge

    def evaluate(self, run):
        return self.passed('the judge liked it')


class SecondJudgeEvaluator(FakeJudgeEvaluator):
    name = 'second_judge_evaluator'


class SameNameAsAlwaysPasses(BaseEvaluator):
    name = 'always_passes'


class Nameless(BaseEvaluator):
    description = 'Forgot its name.'


def factory_with(trajectory=(), report_output=(), llm_judge=(), *, judge=None, **changed_settings):
    return EvaluatorFactory(replace(SETTINGS, **changed_settings), judge, trajectory_evaluator_classes=trajectory,
                            report_output_evaluator_classes=report_output, llm_judge_evaluator_classes=llm_judge)


# ---------------------------------------------------------------------- EvaluatorFactory
class EvaluatorFactoryTest(unittest.TestCase):
    def test_run_order_is_trajectory_then_report_output_then_llm_judge(self):
        judge = object()
        evaluators = factory_with((AlwaysPasses, AlwaysFails), (NeverApplies,), (FakeJudgeEvaluator, SecondJudgeEvaluator),
                                  judge=judge).create_all_in_run_order()
        self.assertEqual([evaluator.name for evaluator in evaluators],
                         ['always_passes', 'always_fails', 'never_applies', 'fake_judge_evaluator',
                          'second_judge_evaluator'])
        self.assertIs(evaluators[3].judge, judge)
        self.assertIs(evaluators[4].judge, judge)                       # one judge, shared
        self.assertTrue(all(evaluator.settings == SETTINGS for evaluator in evaluators))

    def test_default_factory_starts_with_the_trajectory_evaluators_and_has_unique_names(self):
        names = [row['name'] for row in EvaluatorFactory(SETTINGS).describe_all()]
        trajectory_names = [cls.name for cls in TRAJECTORY_EVALUATOR_CLASSES]
        self.assertEqual(names[:len(trajectory_names)], trajectory_names)
        self.assertEqual(len(names), len(set(names)))

    def test_no_judge_is_built_when_there_is_no_judge_evaluator(self):
        factory = factory_with((AlwaysPasses,))
        factory.create_all_in_run_order()
        self.assertIsNone(factory.judge)

    def test_judge_evaluators_are_still_created_when_the_judge_is_switched_off(self):
        evaluators = factory_with((AlwaysPasses,), llm_judge=(FakeJudgeEvaluator,), judge=object(),
                                  llm_judge_enabled=False).create_all_in_run_order()
        self.assertEqual([evaluator.name for evaluator in evaluators], ['always_passes', 'fake_judge_evaluator'])

    def test_duplicate_name_is_refused_and_both_classes_are_named(self):
        factory = factory_with((AlwaysPasses,), (SameNameAsAlwaysPasses,))
        for build in (factory.create_all_in_run_order, factory.describe_all, factory.unknown_requested_names):
            with self.assertRaises(DuplicateEvaluatorNameError) as raised:
                build()
            self.assertIn('always_passes is used by AlwaysPasses, SameNameAsAlwaysPasses', str(raised.exception))

    def test_evaluator_without_a_name_is_refused(self):
        with self.assertRaises(DuplicateEvaluatorNameError) as raised:
            factory_with((AlwaysPasses, Nameless)).create_all_in_run_order()
        self.assertIn('Nameless', str(raised.exception))

    def test_only_filter_keeps_run_order_and_reports_unknown_names(self):
        factory = factory_with((AlwaysPasses, AlwaysFails), (NeverApplies,), (FakeJudgeEvaluator,), judge=object(),
                               only_evaluators=('fake_judge_evaluator', 'no_such_evaluator', 'always_fails', 'typo'))
        self.assertEqual([evaluator.name for evaluator in factory.create_all_in_run_order()],
                         ['always_fails', 'fake_judge_evaluator'])
        self.assertEqual(factory.unknown_requested_names(), ['no_such_evaluator', 'typo'])
        self.assertEqual(factory_with((AlwaysPasses,)).unknown_requested_names(), [])

    def test_only_filter_that_leaves_no_judge_evaluator_builds_no_judge(self):
        factory = factory_with((AlwaysPasses,), llm_judge=(FakeJudgeEvaluator,), only_evaluators=('always_passes',))
        self.assertEqual(len(factory.create_all_in_run_order()), 1)
        self.assertIsNone(factory.judge)

    def test_describe_all_reads_the_class_attributes_without_building_anything(self):
        factory = factory_with((AlwaysFails,), llm_judge=(FakeJudgeEvaluator,), only_evaluators=('always_fails',))
        self.assertEqual(factory.describe_all(), [
            {'name': 'always_fails', 'category': 'tool_use', 'stage': 'keywords', 'method': 'deterministic',
             'description': 'Fails on every run.'},
            {'name': 'fake_judge_evaluator', 'category': 'output_quality', 'stage': 'pipeline', 'method': 'llm_judge',
             'description': 'Asks the judge.'}])
        self.assertIsNone(factory.judge)


# ---------------------------------------------------------------------- EvaluationRunner
class EvaluationRunnerTest(unittest.TestCase):
    RUN = AgentRunRecord([])

    def test_broken_evaluators_become_error_results_and_the_others_still_run(self):
        evaluators = [AlwaysPasses(SETTINGS), RaisesInside(SETTINGS), RaisesEvenWhenCalledSafely(),
                      ReturnsSomethingElse(), NeverApplies(SETTINGS), AlwaysFails(SETTINGS)]
        results = EvaluationRunner().run(evaluators, self.RUN)
        self.assertEqual([(result.evaluator, result.outcome) for result in results], [
            ('always_passes', OUTCOME_PASSED), ('raises_inside', OUTCOME_ERROR),
            ('raises_even_when_called_safely', OUTCOME_ERROR), ('returns_something_else', OUTCOME_ERROR),
            ('never_applies', OUTCOME_SKIPPED), ('always_fails', OUTCOME_FAILED)])
        self.assertEqual(results[1].summary, 'evaluator crashed: RuntimeError: evaluator bug')
        self.assertEqual(results[2].summary, 'evaluator crashed: ValueError: badly broken')
        self.assertEqual(results[2].category, 'safety')
        self.assertIn('returned dict instead of an EvaluationResult', results[3].summary)
        self.assertTrue(all(isinstance(result, EvaluationResult) and result.duration_seconds >= 0 for result in results))

    def test_every_evaluation_is_a_span_in_the_run_log_and_a_line_on_the_terminal(self):
        sink, printed = InMemoryLogSink(), []
        logger = AgentRunLogger(run_id='test-run', sinks=[sink, ConsoleLogSink(print_line=printed.append)])
        EvaluationRunner(logger=logger).run([AlwaysPasses(SETTINGS), AlwaysFails(SETTINGS), NeverApplies(SETTINGS)],
                                            self.RUN)
        self.assertEqual([(event.event_type, event.kind, event.name) for event in sink.events], [
            (EVENT_STARTED, SpanKind.EVALUATION, 'always_passes'), (EVENT_FINISHED, SpanKind.EVALUATION, 'always_passes'),
            (EVENT_STARTED, SpanKind.EVALUATION, 'always_fails'), (EVENT_FINISHED, SpanKind.EVALUATION, 'always_fails'),
            (EVENT_STARTED, SpanKind.EVALUATION, 'never_applies'), (EVENT_FINISHED, SpanKind.EVALUATION, 'never_applies')])
        self.assertEqual(sink.events[3].attributes, {'outcome': 'failed', 'score': 0.25, 'method': 'deterministic'})
        self.assertEqual(sink.events[3].status, STATUS_OK)     # the evaluator worked; it is the AGENT that failed
        self.assertEqual(printed, ['EVAL  < always_passes passed score=1.0', 'EVAL  < always_fails failed score=0.25',
                                   'EVAL  < never_applies skipped'])

    def test_without_a_logger_the_disabled_process_logger_is_used(self):
        self.assertEqual(EvaluationRunner().run([AlwaysPasses(SETTINGS)], self.RUN)[0].outcome, OUTCOME_PASSED)


# ---------------------------------------------------------------------- RunSummaryBuilder
class RunSummaryBuilderTest(unittest.TestCase):
    def test_facts_of_a_healthy_run(self):
        summary = RunSummaryBuilder().build(SyntheticRunBuilder.healthy_pipeline_run())
        self.assertEqual([step['name'] for step in summary['steps']],
                         ['clone', 'install', 'explore', 'keywords', 'onpage', 'offpage', 'bundle'])
        self.assertEqual(summary['steps'][0], {'name': 'clone', 'status': 'ok', 'seconds': 1.0})
        self.assertEqual(summary['counts'], {'events': 69, 'workflow_nodes': 11, 'tool_calls': 11, 'model_calls': 3,
                                             'log_messages': 3})
        self.assertEqual((summary['tool_error_count'], summary['pipeline_errors'], summary['unfinished_spans']),
                         (0, [], []))
        self.assertEqual(summary['model_usage']['calls'], 3)
        self.assertEqual(len(summary['slowest_spans']), 5)
        self.assertEqual(summary['slowest_spans'][0]['kind'], 'model_call')
        self.assertEqual(len(summary['most_called_tools']), 10)
        json.dumps(summary)

    def test_failed_tools_open_spans_and_pipeline_errors(self):
        builder = SyntheticRunBuilder()
        with builder.pipeline_step('keywords', status=STATUS_ERROR, error='keywords: ValueError: x'):
            for _ in range(3):
                builder.tool_call('keyword_data_aggregator', 'enrich', status=STATUS_ERROR, error='TimeoutError: slow')
            builder.tool_call('jev_keyword_judge', 'judge')
        builder.start_span(SpanKind.PIPELINE_STEP, 'onpage')
        summary = RunSummaryBuilder().build(builder.build(pipeline_state={'errors': ['keywords: ValueError: x']}))
        self.assertEqual(summary['tool_error_count'], 3)
        self.assertEqual(summary['most_called_tools'][0],
                         {'tool_call': 'keyword_data_aggregator.enrich', 'calls': 3, 'failed_calls': 3})
        self.assertEqual(summary['unfinished_spans'], [{'kind': 'pipeline_step', 'name': 'onpage', 'stage': 'onpage'}])
        self.assertEqual(summary['pipeline_errors'], ['keywords: ValueError: x'])

    def test_empty_run(self):
        summary = RunSummaryBuilder().build(AgentRunRecord([]))
        self.assertEqual((summary['steps'], summary['wall_clock_seconds'], summary['slowest_spans']), ([], None, []))


# ---------------------------------------------------------------------- the report files
def report_with_every_outcome(improvement_plan=None):
    results = EvaluationRunner().run([AlwaysPasses(SETTINGS), AlwaysFails(SETTINGS), NeverApplies(SETTINGS),
                                      RaisesInside(SETTINGS)], AgentRunRecord([]))
    results[0].findings = [EvaluationFinding('a note from a passed evaluator', severity='info')]
    return EvaluationReport(run_id='run-1', generated_at='2026-11-10T09:00:00+00:00', results=results,
                            improvement_plan=improvement_plan,
                            run_summary=RunSummaryBuilder().build(SyntheticRunBuilder.healthy_pipeline_run()))


class EvaluationReportWriterTest(unittest.TestCase):
    def test_json_report_round_trips_and_survives_values_json_cannot_represent(self):
        report = report_with_every_outcome({'summary': 'do better'})
        with tempfile.TemporaryDirectory() as folder:
            written = EvaluationReportWriter().write(report, Path(folder) / 'evaluation')
            self.assertEqual(sorted(written), ['markdown_path', 'report_path'])
            data = json.loads(Path(written['report_path']).read_text(encoding='utf-8'))
            self.assertTrue(Path(written['markdown_path']).name == 'evaluation_report.md')
        self.assertEqual(data, json.loads(json.dumps(report.to_json_dict(), default=str)))
        self.assertEqual((data['run_id'], data['overall_score'], data['all_passed']), ('run-1', 0.625, False))
        self.assertEqual(data['outcome_counts'], {'passed': 1, 'failed': 1, 'skipped': 1, 'error': 1})
        self.assertEqual(data['results'][1]['findings'][0]['evidence']['path'], '/tmp/x')
        self.assertEqual(data['improvement_plan'], {'summary': 'do better'})

    def test_markdown_has_every_section(self):
        markdown = EvaluationReportMarkdown().render(report_with_every_outcome({'summary': 'do better'}))
        for expected in ('# Agent evaluation report', '**Verdict: FAILED**. Overall score: 0.625',
                         '1 passed, 1 failed, 1 skipped, 1 error', '## Evaluators', '## Failed evaluators',
                         '### always_fails (score 0.25)', '- [warning] tool | broke',
                         '  - suggestion: fix the tool', 'Suggestions:', '- do | this instead',
                         '## Notes from passed evaluators', '- [info] a note from a passed evaluator',
                         '## Evaluators that crashed', '- **raises_inside**: evaluator crashed: RuntimeError: evaluator bug',
                         '## Skipped evaluators', '- **never_applies**: the stage did not run',
                         '## Run summary', '- **steps**:', '  - name: clone, status: ok, seconds: 1.0',
                         '## Improvement plan', '- **summary**: do better'):
            self.assertIn(expected, markdown)

    def test_awkward_characters_cannot_break_the_table(self):
        lines = EvaluationReportMarkdown().render(report_with_every_outcome()).splitlines()
        table = lines[lines.index('## Evaluators') + 2:]
        table = table[:table.index('')]
        self.assertEqual(len(table), 2 + 4)       # header, separator, one row per evaluator: no row was split
        row = next(line for line in table if line.startswith('| always_fails '))
        self.assertEqual(row, '| always_fails | failed | 0.25 | deterministic | keywords | '
                              'a \\| pipe, a `backtick` and a second line |')
        evidence = next(line for line in lines if line.startswith('  - evidence: '))
        self.assertEqual(evidence.count('`'), 2)  # the backticks inside the evidence cannot close the code span

    def test_improvement_plan_of_any_shape_is_rendered(self):
        nested = current = {}
        for level in range(12):
            current['level'] = {'depth': level}
            current = current['level']
        plans = {
            'no plan': (None, None), 'empty plan': ({}, None),
            'skipped': ({'skipped': 'OPENROUTER_API_KEY not set'}, 'Not written: OPENROUTER_API_KEY not set.'),
            'text': ('just | a sentence\nover two lines', '- just | a sentence over two lines'),
            'list': (['first', {'title': 'second', 'steps': ['a', 'b']}, 3, None], '  - **title**: second'),
            'usual': ({'summary': 'ok', 'priorities': [{'title': 'fix keywords', 'evidence': ['e1'], 'effort': 2}],
                       'score': 0.5, 'empty': [], 7: 'number key'}, '    - **title**: fix keywords'),
            'very deep': (nested, '- **level**:'),
        }
        for label, (plan, expected) in plans.items():
            with self.subTest(label):
                markdown = EvaluationReportMarkdown().render(report_with_every_outcome(plan))
                self.assertEqual('## Improvement plan' in markdown, expected is not None)
                if expected:
                    self.assertIn(expected, markdown)

    def test_findings_given_as_plain_dicts_or_text_are_tolerated(self):
        report = report_with_every_outcome()
        report.results[1].findings = [{'message': 'a dict finding', 'severity': 'critical'}, 'a text finding']
        markdown = EvaluationReportMarkdown().render(report)
        self.assertIn('- [critical] a dict finding', markdown)
        self.assertIn('- [none] a text finding', markdown)


# ---------------------------------------------------------------------- AgentEvaluationWorkflow
class FakeAdvisor:
    def __init__(self, plan=None, unavailable=None, error=None, gives_up_because=None):
        self.plan = {'summary': 'tighten the keyword prompt'} if plan is None else plan
        self.unavailable, self.error, self.calls = unavailable, error, []
        self.gives_up_because = gives_up_because     # like the real advisor: advise() returns None, reason kept
        self.last_failure_reason = None

    def unavailable_reason(self):
        return self.unavailable

    def advise(self, run, results):
        self.calls.append((run.run_id, [result.evaluator for result in results]))
        if self.error:
            raise self.error
        if self.gives_up_because:
            self.last_failure_reason = self.gives_up_because
            return None
        return self.plan


class FakeScorePublisher:
    def __init__(self, error=None):
        self.error, self.published = error, {}

    def publish(self, run_id, scores):
        if self.error:
            raise self.error
        self.published[run_id] = list(scores)
        return len(self.published[run_id])

    def trace_url(self, run_id):
        return 'http://localhost:3000/trace/' + run_id


class AgentEvaluationWorkflowTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.run_dir = self.root / 'runs' / 'healthy-run'
        self.reports_dir = self.root / 'seo_reports'
        (self.reports_dir / 'keywords').mkdir(parents=True)
        (self.reports_dir / 'keywords' / 'keyword_map.json').write_text('{"pages": []}', encoding='utf-8')
        SyntheticRunBuilder.healthy_pipeline_builder().write_log(self.run_dir)
        self.advisor, self.publisher = FakeAdvisor(), FakeScorePublisher()

    def workflow(self, evaluator_classes=TRAJECTORY_EVALUATOR_CLASSES, *, record_loader=None, **changed_settings):
        """The workflow with the given deterministic evaluators (no judge evaluators), the fake advisor and the fake
        publisher of this test."""
        return AgentEvaluationWorkflow(
            settings=replace(SETTINGS, **changed_settings), record_loader=record_loader, advisor=self.advisor,
            score_publisher=self.publisher, evaluator_factory=factory_with(evaluator_classes, **changed_settings))

    def run_quietly(self, workflow, *arguments, **keywords):
        self.terminal = io.StringIO()
        with redirect_stdout(self.terminal):
            return workflow.run(*arguments, **keywords)

    def test_end_to_end_writes_the_report_the_manifest_and_publishes_the_scores(self):
        state = {'errors': [], 'github_url': 'https://github.com/example/site'}
        result = self.run_quietly(self.workflow(), self.run_dir, reports_dir=self.reports_dir, pipeline_state=state)
        out_dir = self.run_dir / 'evaluation'
        self.assertEqual(result, {'out_dir': str(out_dir), 'report_path': str(out_dir / 'evaluation_report.json'),
                                  'markdown_path': str(out_dir / 'evaluation_report.md'), 'overall_score': 1.0,
                                  'all_passed': True, 'trace_url': 'http://localhost:3000/trace/healthy-run',
                                  'outcome_counts': {'passed': 15, 'failed': 0, 'skipped': 0, 'error': 0}})
        report = json.loads((out_dir / 'evaluation_report.json').read_text(encoding='utf-8'))
        self.assertEqual(report['run_id'], 'healthy-run')
        self.assertEqual([row['evaluator'] for row in report['results']], [cls.name for cls in TRAJECTORY_EVALUATOR_CLASSES])
        self.assertEqual(report['improvement_plan'], {'summary': 'tighten the keyword prompt'})
        self.assertEqual(report['run_summary']['counts']['tool_calls'], 11)
        self.assertRegex(report['generated_at'], r'^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d\+00:00$')
        self.assertIn('**Verdict: PASSED**', (out_dir / 'evaluation_report.md').read_text(encoding='utf-8'))
        manifest = json.loads((self.run_dir / 'run_manifest.json').read_text(encoding='utf-8'))
        self.assertEqual(manifest, {'run_id': 'healthy-run', 'reports_dir': str(self.reports_dir), 'pipeline_state': state})
        self.assertEqual(self.advisor.calls, [('healthy-run', [cls.name for cls in TRAJECTORY_EVALUATOR_CLASSES])])
        self.assertFalse((self.run_dir / 'seo_reports').exists())      # SEO_EVAL_KEEP_REPORTS is off by default
        terminal = self.terminal.getvalue()
        for expected in ('evaluation: PASSED, overall score 1.0 (15 passed, 0 failed, 0 skipped, 0 error)',
                         'evaluation: 17 scores published to Langfuse', 'evaluation report: ' + result['markdown_path'],
                         'evaluation: Langfuse trace: http://localhost:3000/trace/healthy-run'):
            self.assertIn(expected, terminal)

    def test_published_scores_follow_the_documented_scheme(self):
        classes = (AlwaysPasses, AlwaysFails, NeverApplies, RaisesInside)
        result = self.run_quietly(self.workflow(classes), self.run_dir)
        scores = {score['name']: score for score in self.publisher.published['healthy-run']}
        self.assertEqual(list(scores), ['eval.always_passes', 'eval.always_fails', 'eval.never_applies.outcome',
                                        'eval.raises_inside.outcome', 'eval.overall_score', 'eval.verdict'])
        self.assertEqual({name: (score['value'], score['data_type']) for name, score in scores.items()}, {
            'eval.always_passes': (1.0, 'NUMERIC'), 'eval.always_fails': (0.25, 'NUMERIC'),
            'eval.never_applies.outcome': ('skipped', 'CATEGORICAL'), 'eval.raises_inside.outcome': ('error', 'CATEGORICAL'),
            'eval.overall_score': (0.625, 'NUMERIC'), 'eval.verdict': ('failed', 'CATEGORICAL')})
        self.assertEqual(scores['eval.always_fails']['comment'], AWKWARD_TEXT)
        self.assertEqual(scores['eval.always_fails']['metadata'],
                         {'outcome': 'failed', 'category': 'tool_use', 'method': 'deterministic', 'stage': 'keywords'})
        self.assertEqual(scores['eval.never_applies.outcome']['comment'], 'the stage did not run')
        self.assertEqual((result['all_passed'], result['overall_score']), (False, 0.625))
        self.assertIn('evaluation: failed evaluators: always_fails', self.terminal.getvalue())
        self.assertIn('evaluation: crashed evaluators: raises_inside', self.terminal.getvalue())

    def test_long_summary_is_cut_in_the_score_comment_and_no_overall_score_without_scores(self):
        class LongSummary(AlwaysPasses):
            def evaluate(self, run):
                return self.passed('x' * 2000)
        self.run_quietly(self.workflow((LongSummary,)), self.run_dir)
        self.assertEqual(len(self.publisher.published['healthy-run'][0]['comment']), 500)
        self.run_quietly(self.workflow((NeverApplies,)), self.run_dir)
        self.assertEqual([score['name'] for score in self.publisher.published['healthy-run']],
                         ['eval.never_applies.outcome', 'eval.verdict'])
        self.assertEqual(self.publisher.published['healthy-run'][-1]['value'], 'passed')

    def test_unavailable_or_failing_advisor_is_recorded_and_the_report_is_still_written(self):
        self.advisor = FakeAdvisor(unavailable='SEO_EVAL_LLM_JUDGE=0')
        result = self.run_quietly(self.workflow((AlwaysPasses,)), self.run_dir)
        report = json.loads(Path(result['report_path']).read_text(encoding='utf-8'))
        self.assertEqual(report['improvement_plan'], {'skipped': 'SEO_EVAL_LLM_JUDGE=0'})
        self.assertEqual(self.advisor.calls, [])

        self.advisor = FakeAdvisor(error=RuntimeError('provider down'))
        result = self.run_quietly(self.workflow((AlwaysPasses,)), self.run_dir)
        report = json.loads(Path(result['report_path']).read_text(encoding='utf-8'))
        self.assertEqual(report['improvement_plan'],
                         {'skipped': 'evaluation: the improvement advisor failed: RuntimeError: provider down'})
        self.assertEqual(self.terminal.getvalue().count('the improvement advisor failed'), 1)
        self.assertIn('Not written: evaluation: the improvement advisor failed',
                      Path(result['markdown_path']).read_text(encoding='utf-8'))

    def test_advisor_that_gives_up_leaves_its_reason_in_the_report(self):
        self.advisor = FakeAdvisor(gives_up_because='JudgeAnswerError: three unusable answers')
        result = self.run_quietly(self.workflow((AlwaysPasses,)), self.run_dir)
        report = json.loads(Path(result['report_path']).read_text(encoding='utf-8'))
        self.assertEqual(report['improvement_plan'], {'skipped': 'JudgeAnswerError: three unusable answers'})
        self.assertIn('Not written: JudgeAnswerError: three unusable answers',
                      Path(result['markdown_path']).read_text(encoding='utf-8'))

    def test_failing_publisher_is_logged_once_and_the_report_is_still_written(self):
        self.publisher = FakeScorePublisher(error=ConnectionError('langfuse is not running'))
        result = self.run_quietly(self.workflow((AlwaysPasses,)), self.run_dir)
        self.assertIsNone(result['trace_url'])
        self.assertTrue(Path(result['report_path']).is_file())
        self.assertEqual(self.terminal.getvalue().count('publishing the scores to Langfuse failed'), 1)

    def test_missing_advisor_or_publisher_module_only_switches_that_helper_off(self):
        workflow = AgentEvaluationWorkflow(settings=SETTINGS, evaluator_factory=factory_with((AlwaysPasses,)))
        with patch.object(AgentEvaluationWorkflow, 'default_advisor', side_effect=ImportError('No module named llm_judge')), \
                patch.object(AgentEvaluationWorkflow, 'default_score_publisher', side_effect=ImportError('No module')):
            result = self.run_quietly(workflow, self.run_dir)
        report = json.loads(Path(result['report_path']).read_text(encoding='utf-8'))
        self.assertIn('the improvement advisor is not installed', report['improvement_plan']['skipped'])
        self.assertIsNone(result['trace_url'])

    def test_keep_reports_copies_them_once_and_a_copy_problem_never_fails_the_evaluation(self):
        self.run_quietly(self.workflow((AlwaysPasses,), keep_reports=True), self.run_dir, reports_dir=self.reports_dir)
        kept = self.run_dir / 'seo_reports'
        self.assertEqual((kept / 'keywords' / 'keyword_map.json').read_text(encoding='utf-8'), '{"pages": []}')

        # evaluated again from its kept copy: source and target are the same folder, nothing to copy, nothing logged
        result = self.run_quietly(self.workflow((AlwaysPasses,), keep_reports=True), self.run_dir, reports_dir=kept)
        self.assertNotIn('could not copy', self.terminal.getvalue())
        self.assertTrue(result['all_passed'])

        # the run folder lies inside the reports folder: copying would never end, so it is refused and logged
        inner_run = self.reports_dir / 'runs' / 'inner'
        SyntheticRunBuilder.healthy_pipeline_builder().write_log(inner_run)
        result = self.run_quietly(self.workflow((AlwaysPasses,), keep_reports=True), inner_run, reports_dir=self.reports_dir)
        self.assertEqual(self.terminal.getvalue().count('could not copy the reports into the run folder'), 1)
        self.assertTrue(Path(result['report_path']).is_file())
        self.assertFalse((inner_run / 'seo_reports').exists())

    def test_manifest_that_cannot_be_written_never_fails_the_evaluation(self):
        class LoaderWithoutManifest(AgentRunRecordLoader):
            def write_manifest(self, run_dir, run_id, reports_dir, pipeline_state):
                raise PermissionError('read-only run folder')
        result = self.run_quietly(self.workflow((AlwaysPasses,), record_loader=LoaderWithoutManifest()), self.run_dir)
        self.assertTrue(Path(result['report_path']).is_file())
        self.assertIn('could not write the run manifest: PermissionError: read-only run folder', self.terminal.getvalue())

    def test_run_can_be_evaluated_again_later_from_its_manifest(self):
        state = {'errors': ['keywords: ValueError: no provider']}
        first = self.run_quietly(self.workflow(), self.run_dir, reports_dir=self.reports_dir, pipeline_state=state)
        second = self.run_quietly(self.workflow(), self.run_dir)       # no reports_dir, no pipeline_state this time
        self.assertEqual(first['outcome_counts'], {'passed': 14, 'failed': 1, 'skipped': 0, 'error': 0})
        self.assertEqual(second['outcome_counts'], first['outcome_counts'])
        self.assertIn('evaluation: failed evaluators: optional_step_failures', self.terminal.getvalue())
        manifest = json.loads((self.run_dir / 'run_manifest.json').read_text(encoding='utf-8'))
        self.assertEqual((manifest['reports_dir'], manifest['pipeline_state']), (str(self.reports_dir), state))

    def test_unknown_name_in_the_only_filter_is_said_on_the_terminal(self):
        result = self.run_quietly(self.workflow((AlwaysPasses, AlwaysFails), only_evaluators=('always_passes', 'typo')),
                                  self.run_dir)
        self.assertEqual(result['outcome_counts']['passed'], 1)
        self.assertIn('SEO_EVAL_ONLY names no evaluator called typo', self.terminal.getvalue())

    def test_switched_off_does_nothing_and_says_so(self):
        class LoaderThatMustNotBeUsed:
            def load(self, *arguments, **keywords):
                raise AssertionError('a switched-off evaluation must not read the run')
        result = self.run_quietly(self.workflow(enabled=False, record_loader=LoaderThatMustNotBeUsed()), self.run_dir,
                                  reports_dir=self.reports_dir, pipeline_state={'errors': []})
        self.assertEqual(result, {'out_dir': None, 'report_path': None, 'markdown_path': None, 'overall_score': None,
                                  'all_passed': None, 'outcome_counts': None, 'trace_url': None, 'skipped': 'SEO_EVALS=0'})
        self.assertIn('evaluation skipped: SEO_EVALS=0', self.terminal.getvalue())
        self.assertEqual(sorted(path.name for path in self.run_dir.iterdir()), ['agent_run_log.jsonl'])
        self.assertEqual((self.advisor.calls, self.publisher.published), ([], {}))


# ---------------------------------------------------------------------- the command line
class EvaluationCommandLineTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.healthy_run_dir = self.root / 'healthy'
        SyntheticRunBuilder.healthy_pipeline_builder().write_log(self.healthy_run_dir)
        self.crashed_run_dir = self.root / 'crashed'
        crashed = SyntheticRunBuilder(run_id='crashed-run')
        crashed.start_span(SpanKind.PIPELINE_STEP, 'clone')
        crashed.write_log(self.crashed_run_dir)
        self.workflow_settings = []

    def workflow_with_fakes(self, settings):
        """What the command line builds, minus the model and Langfuse."""
        self.workflow_settings.append(settings)
        factory = EvaluatorFactory(settings, trajectory_evaluator_classes=TRAJECTORY_EVALUATOR_CLASSES,
                                   report_output_evaluator_classes=(), llm_judge_evaluator_classes=())
        return AgentEvaluationWorkflow(settings=settings, evaluator_factory=factory, advisor=FakeAdvisor(),
                                       score_publisher=FakeScorePublisher())

    def command(self, *arguments):
        self.terminal = io.StringIO()
        with redirect_stdout(self.terminal):
            return main([str(argument) for argument in arguments], workflow_factory=self.workflow_with_fakes)

    def test_list_prints_every_evaluator_without_a_run(self):
        self.assertEqual(self.command('--list'), EXIT_OK)
        printed = self.terminal.getvalue()
        for evaluator_class in TRAJECTORY_EVALUATOR_CLASSES:
            self.assertIn(evaluator_class.name + '  [deterministic, stage pipeline, ' + evaluator_class.category + ']',
                          printed)
            self.assertIn('    ' + evaluator_class.description, printed)
        self.assertEqual(self.workflow_settings, [])

    def test_healthy_run_exits_zero_and_writes_the_report(self):
        self.assertEqual(self.command(self.healthy_run_dir, '--no-llm-judge', '--fail-on-failed'), EXIT_OK)
        self.assertTrue((self.healthy_run_dir / 'evaluation' / 'evaluation_report.json').is_file())
        self.assertTrue((self.healthy_run_dir / 'evaluation' / 'evaluation_report.md').is_file())
        self.assertFalse(self.workflow_settings[0].llm_judge_enabled)

    def test_the_log_file_itself_can_be_given(self):
        self.assertEqual(self.command(self.healthy_run_dir / 'agent_run_log.jsonl'), EXIT_OK)
        self.assertTrue((self.healthy_run_dir / 'evaluation' / 'evaluation_report.json').is_file())

    def test_fail_on_failed_turns_a_failed_evaluation_into_exit_code_one(self):
        self.assertEqual(self.command(self.crashed_run_dir), EXIT_OK)
        self.assertEqual(self.command(self.crashed_run_dir, '--fail-on-failed'), EXIT_FAILURE)
        self.assertIn('evaluation: FAILED', self.terminal.getvalue())

    def test_only_runs_the_named_evaluators(self):
        self.assertEqual(self.command(self.healthy_run_dir, '--only', 'run_log_integrity, secret_leak_scan'), EXIT_OK)
        report = json.loads((self.healthy_run_dir / 'evaluation' / 'evaluation_report.json').read_text(encoding='utf-8'))
        self.assertEqual([row['evaluator'] for row in report['results']], ['run_log_integrity', 'secret_leak_scan'])

    def test_invalid_input_is_rejected_with_a_clear_message(self):
        empty_run_dir = self.root / 'empty'
        empty_run_dir.mkdir()
        (empty_run_dir / 'agent_run_log.jsonl').write_text('', encoding='utf-8')
        cases = ((('--no-llm-judge',), 'error: give the run folder to evaluate'),
                 ((self.root / 'no-such-run',), 'error: run folder not found: ' + str(self.root / 'no-such-run')),
                 ((empty_run_dir,), 'is missing or empty'),
                 ((self.root,), 'is missing or empty'),
                 ((self.healthy_run_dir, '--only', 'run_log_integrity,typo'), 'error: no evaluator is called typo'))
        for arguments, message in cases:
            with self.subTest(message):
                self.assertEqual(self.command(*arguments), EXIT_INVALID_INPUT)
                self.assertIn(message, self.terminal.getvalue())
        self.assertEqual(self.workflow_settings, [])
        self.assertFalse((empty_run_dir / 'evaluation').exists())

    def test_explicit_command_evaluates_even_when_the_pipeline_step_is_switched_off(self):
        with patch.dict(os.environ, {'SEO_EVALS': '0', 'SEO_EVAL_ONLY': 'run_log_integrity', 'SEO_EVAL_MAX_COST_USD': ''}):
            self.assertFalse(EvaluationSettings.from_environment().enabled)
            self.assertEqual(self.command(self.healthy_run_dir), EXIT_OK)
        self.assertTrue(self.workflow_settings[0].enabled)
        self.assertEqual(self.workflow_settings[0].only_evaluators, ('run_log_integrity',))
        self.assertNotIn('evaluation skipped', self.terminal.getvalue())
        self.assertTrue((self.healthy_run_dir / 'evaluation' / 'evaluation_report.json').is_file())

    def test_empty_switches_copied_from_env_example_keep_their_defaults(self):
        settings = EvaluationSettings.from_environment({'SEO_EVALS': '', 'SEO_EVAL_LLM_JUDGE': ' ',
                                                        'SEO_EVAL_KEEP_REPORTS': ''})
        self.assertEqual((settings.enabled, settings.llm_judge_enabled, settings.keep_reports), (True, True, False))

    def test_arguments_win_over_the_environment(self):
        with patch.dict(os.environ, {'SEO_EVALS': '0', 'SEO_EVAL_ONLY': 'a,b', 'SEO_EVAL_LLM_JUDGE': '1'}):
            from_environment = settings_from(parse_args(['run']))
            from_arguments = settings_from(parse_args(['run', '--only', ' x , y,', '--no-llm-judge']))
        self.assertEqual((from_environment.enabled, from_environment.only_evaluators, from_environment.llm_judge_enabled),
                         (True, ('a', 'b'), True))
        self.assertEqual((from_arguments.enabled, from_arguments.only_evaluators, from_arguments.llm_judge_enabled),
                         (True, ('x', 'y'), False))


if __name__ == '__main__':
    unittest.main()
