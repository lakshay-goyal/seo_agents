"""The structured agent run log (shared/observability/ + the step logger's listeners): spans, points, parents,
sinks, secret redaction, payload summaries and settings. Everything runs in memory or in a temp folder."""

from concurrent.futures import ThreadPoolExecutor
from contextlib import redirect_stdout
from dataclasses import dataclass
import io
import json
from pathlib import Path
import tempfile
import unittest

from seo_agents.shared.observability.agent_run_event import (EVENT_FINISHED, EVENT_POINT, EVENT_STARTED, STATUS_ERROR,
                                                             STATUS_OK, STATUS_SKIPPED, AgentRunEvent, PointKind, SpanKind)
from seo_agents.shared.observability.agent_run_log_sinks import (RUN_LOG_FILE_NAME, AgentRunLogSink, ConsoleLogSink,
                                                                 InMemoryLogSink, JsonlFileLogSink)
from seo_agents.shared.observability.agent_run_logger import (AgentRunLogger, get_agent_run_logger, new_run_id,
                                                              reset_agent_run_logger, set_agent_run_logger)
from seo_agents.shared.observability.observability_settings import (DEFAULT_PAYLOAD_CHARS, DEFAULT_TOOL_CALL_LIMIT,
                                                                    ObservabilitySettings)
from seo_agents.shared.observability.payload_summarizer import PayloadSummarizer
from seo_agents.shared.observability.secret_redactor import REDACTED, SecretRedactor
from seo_agents.shared.workflow_support import step_logger


def logger_with_memory_sink(**options):
    sink = InMemoryLogSink()
    return AgentRunLogger('run-1', [sink], redactor=SecretRedactor(environment={}), **options), sink


def events_of(sink, event_type=None, kind=None):
    return [event for event in sink.events
            if (event_type is None or event.event_type == event_type) and (kind is None or event.kind == kind)]


class FailingSink(AgentRunLogSink):
    def __init__(self):
        self.writes = 0

    def write(self, event):
        self.writes += 1
        raise OSError('disk full')


class ClosableSink(InMemoryLogSink):
    closed = False

    def close(self):
        self.closed = True


class AgentRunEventTests(unittest.TestCase):
    def test_json_dict_leaves_out_empty_fields_and_round_trips(self):
        event = AgentRunEvent(run_id='r', sequence=3, timestamp='2026-11-10T09:00:00.000+00:00', event_type=EVENT_POINT,
                              kind=PointKind.MESSAGE, name='log', message='hello')
        data = event.to_json_dict()
        self.assertEqual(set(data), {'run_id', 'sequence', 'timestamp', 'event_type', 'kind', 'name', 'message'})
        self.assertEqual(AgentRunEvent.from_json_dict(json.loads(json.dumps(data))), event)

    def test_from_json_dict_tolerates_unknown_and_missing_keys(self):
        event = AgentRunEvent.from_json_dict({'name': 'x', 'not_a_field': 1, 'attributes': 'not a dict'})
        self.assertEqual((event.name, event.event_type, event.kind, event.attributes), ('x', EVENT_POINT, PointKind.MESSAGE, {}))


class AgentRunLoggerSpanTests(unittest.TestCase):
    def test_span_writes_started_then_finished_with_output_and_attributes(self):
        logger, sink = logger_with_memory_sink()
        with logger.span(SpanKind.TOOL_CALL, 'content_writer.write', input={'skill': 'page-plan'},
                         attributes={'tool': 'content_writer'}) as span:
            span.set_output({'attempts': 2})
            span.add_attributes(tier='mid')
        started, finished = sink.events
        self.assertEqual((started.event_type, finished.event_type), (EVENT_STARTED, EVENT_FINISHED))
        self.assertEqual((started.sequence, finished.sequence), (1, 2))
        self.assertEqual(started.span_id, finished.span_id)
        self.assertEqual(started.input, {'skill': 'page-plan'})
        self.assertEqual((finished.status, finished.output), (STATUS_OK, {'attempts': 2}))
        self.assertEqual(finished.attributes, {'tool': 'content_writer', 'tier': 'mid'})
        self.assertGreaterEqual(finished.duration_seconds, 0)
        self.assertEqual(started.run_id, 'run-1')

    def test_spans_opened_inside_a_span_are_its_children_and_points_too(self):
        logger, sink = logger_with_memory_sink()
        with logger.span(SpanKind.WORKFLOW_NODE, 'onpage.load') as node:
            with logger.span(SpanKind.TOOL_CALL, 'page_context.build') as tool:
                logger.point(PointKind.MESSAGE, 'log', message='inside the tool')
            logger.point(PointKind.MESSAGE, 'log', message='inside the node')
        logger.point(PointKind.MESSAGE, 'log', message='outside')
        self.assertIsNone(node.parent_span_id)
        self.assertEqual(tool.parent_span_id, node.span_id)
        points = events_of(sink, EVENT_POINT)
        self.assertEqual([point.parent_span_id for point in points], [tool.span_id, node.span_id, None])

    def test_exception_finishes_the_span_with_error_and_is_raised_again(self):
        logger, sink = logger_with_memory_sink()
        with self.assertRaises(ValueError):
            with logger.span(SpanKind.TOOL_CALL, 'safe_xml_parser.parse'):
                raise ValueError('not well-formed')
        finished = events_of(sink, EVENT_FINISHED)[0]
        self.assertEqual((finished.status, finished.error), (STATUS_ERROR, 'ValueError: not well-formed'))
        # the failed span is no longer the current one
        with logger.span(SpanKind.TOOL_CALL, 'next') as following:
            pass
        self.assertIsNone(following.parent_span_id)

    def test_mark_error_and_mark_skipped_set_the_status_without_an_exception(self):
        logger, sink = logger_with_memory_sink()
        with logger.span(SpanKind.PIPELINE_STEP, 'keywords') as failed:
            failed.mark_error('RuntimeError: no API key')
        with logger.span(SpanKind.PIPELINE_STEP, 'offpage') as skipped:
            skipped.mark_skipped('not requested')
        first, second = events_of(sink, EVENT_FINISHED)
        self.assertEqual((first.status, first.error), (STATUS_ERROR, 'RuntimeError: no API key'))
        self.assertEqual((second.status, second.attributes['skip_reason']), (STATUS_SKIPPED, 'not requested'))

    def test_explicit_start_and_finish_pair_and_second_finish_is_ignored(self):
        logger, sink = logger_with_memory_sink()
        handle = logger.start_span(SpanKind.MODEL_CALL, 'onpage:page-plan', input=[{'role': 'human', 'content': 'hi'}])
        with logger.span(SpanKind.TOOL_CALL, 'unrelated') as unrelated:
            pass
        self.assertIsNone(unrelated.parent_span_id)   # start_span does not make its span the current one
        logger.finish_span(handle, output='answer', attributes={'input_tokens': 12})
        logger.finish_span(handle, output='again')
        model_events = events_of(sink, kind=SpanKind.MODEL_CALL)
        self.assertEqual(len(model_events), 2)
        self.assertEqual((model_events[1].output, model_events[1].attributes), ('answer', {'input_tokens': 12}))

    def test_explicit_parent_span_id_wins(self):
        logger, _ = logger_with_memory_sink()
        with logger.span(SpanKind.WORKFLOW_NODE, 'a'):
            handle = logger.start_span(SpanKind.TOOL_CALL, 't', parent_span_id='chosen-parent')
        self.assertEqual(handle.parent_span_id, 'chosen-parent')

    def test_run_and_pipeline_step_are_fallback_parents_and_step_names_the_stage(self):
        logger, sink = logger_with_memory_sink()
        run = logger.start_span(SpanKind.RUN, 'seo-pipeline', attributes={'phase': 'analyze'})
        logger.point(PointKind.MESSAGE, 'log', message='before any step')
        step = logger.start_span(SpanKind.PIPELINE_STEP, 'keywords')
        logger.point(PointKind.MESSAGE, 'log', message='in the step')
        logger.finish_span(step)
        logger.point(PointKind.MESSAGE, 'log', message='after the step')
        logger.finish_span(run)
        before, inside, after = events_of(sink, EVENT_POINT)
        self.assertEqual((before.parent_span_id, before.stage), (run.span_id, None))
        self.assertEqual((inside.parent_span_id, inside.stage), (step.span_id, 'keywords'))
        self.assertEqual((after.parent_span_id, after.stage), (run.span_id, None))
        self.assertEqual(step.parent_span_id, run.span_id)

    def test_worker_thread_spans_attach_to_the_running_pipeline_step(self):
        logger, sink = logger_with_memory_sink()
        step = logger.start_span(SpanKind.PIPELINE_STEP, 'onpage')

        def tool_call_on_a_pool_thread(number):
            with logger.span(SpanKind.TOOL_CALL, 'tool.' + str(number)) as span:
                return span.parent_span_id

        with logger.span(SpanKind.WORKFLOW_NODE, 'onpage.page_plan') as node:
            with ThreadPoolExecutor(max_workers=2) as pool:
                parents = list(pool.map(tool_call_on_a_pool_thread, range(4)))
        logger.finish_span(step)
        # a pool thread does not inherit the node span (context variable), so it falls back to the step
        self.assertEqual(parents, [step.span_id] * 4)
        self.assertEqual(node.parent_span_id, step.span_id)
        self.assertEqual({event.stage for event in events_of(sink, kind=SpanKind.TOOL_CALL)}, {'onpage'})
        self.assertEqual(sorted(event.sequence for event in sink.events), list(range(1, len(sink.events) + 1)))

    def test_disabled_logger_writes_nothing_and_still_runs_the_block(self):
        sink = InMemoryLogSink()
        logger = AgentRunLogger('off', [sink], enabled=False)
        with logger.span(SpanKind.TOOL_CALL, 't', input={'a': 1}) as span:
            span.set_output('x')
            ran = True
        logger.point(PointKind.MESSAGE, 'log', message='m')
        handle = logger.start_span(SpanKind.MODEL_CALL, 'm')
        logger.finish_span(handle, output='y')
        logger.attach_to_step_logger()
        self.assertTrue(ran)
        self.assertIsNone(span.span_id)
        self.assertEqual(sink.events, [])
        self.assertFalse(logger.listening_to_step_logger)

    def test_disabled_logger_does_not_swallow_exceptions(self):
        logger = AgentRunLogger('off', enabled=False)
        with self.assertRaises(KeyError):
            with logger.span(SpanKind.TOOL_CALL, 't'):
                raise KeyError('missing')


class AgentRunLoggerPayloadTests(unittest.TestCase):
    def test_secrets_are_redacted_in_every_text_of_an_event(self):
        sink = InMemoryLogSink()
        logger = AgentRunLogger('r', [sink], redactor=SecretRedactor(environment={'OPENROUTER_API_KEY': 'super-secret-value'}))
        with self.assertRaises(RuntimeError):
            with logger.span(SpanKind.TOOL_CALL, 't', input={'header': 'Bearer abcdefghijklmnopqrstuvwxyz'},
                             attributes={'note': 'key super-secret-value'}):
                raise RuntimeError('401 for super-secret-value')
        logger.point(PointKind.MESSAGE, 'log', message='using super-secret-value')
        text = json.dumps([event.to_json_dict() for event in sink.events])
        self.assertNotIn('super-secret-value', text)
        self.assertNotIn('abcdefghijklmnopqrstuvwxyz', text)
        self.assertIn('[REDACTED:OPENROUTER_API_KEY]', text)

    def test_large_and_unknown_values_are_summarized(self):
        logger, sink = logger_with_memory_sink(summarizer=PayloadSummarizer(max_text_chars=10))
        with logger.span(SpanKind.TOOL_CALL, 't', input={'text': 'x' * 50, 'thing': object()}) as span:
            span.set_output(list(range(100)))
        started, finished = sink.events
        self.assertEqual(started.input, {'text': 'x' * 10 + '... [+40 chars]', 'thing': '<object>'})
        self.assertEqual(len(finished.output), 21)
        self.assertEqual(finished.output[-1], '... +80 more items')

    def test_a_failing_sink_is_reported_once_and_the_others_keep_working(self):
        failing, memory = FailingSink(), InMemoryLogSink()
        logger = AgentRunLogger('r', [failing, memory], redactor=SecretRedactor(environment={}))
        terminal = io.StringIO()
        with redirect_stdout(terminal):
            logger.point(PointKind.MESSAGE, 'log', message='one')
            logger.point(PointKind.MESSAGE, 'log', message='two')
        self.assertEqual(failing.writes, 1)
        self.assertEqual(len(memory.events), 2)
        self.assertEqual(terminal.getvalue().count('WARNING: run log sink FailingSink disabled'), 1)

    def test_add_sink_and_close(self):
        logger, _ = logger_with_memory_sink()
        added = ClosableSink()
        logger.add_sink(added)
        logger.point(PointKind.MESSAGE, 'log', message='m')
        logger.close()
        self.assertEqual(len(added.events), 1)
        self.assertTrue(added.closed)


class ProcessWideLoggerTests(unittest.TestCase):
    def tearDown(self):
        reset_agent_run_logger()

    def test_disabled_until_a_logger_is_set_and_disabled_again_after_reset(self):
        self.assertFalse(get_agent_run_logger().enabled)
        logger, _ = logger_with_memory_sink()
        previous = set_agent_run_logger(logger)
        self.assertFalse(previous.enabled)
        self.assertIs(get_agent_run_logger(), logger)
        self.assertIs(reset_agent_run_logger(), logger)
        self.assertFalse(get_agent_run_logger().enabled)

    def test_new_run_ids_are_sortable_and_unique(self):
        first, second = new_run_id(), new_run_id()
        self.assertRegex(first, r'^\d{8}T\d{6}Z-[0-9a-f]{8}$')
        self.assertNotEqual(first, second)


class StepLoggerListenerTests(unittest.TestCase):
    def setUp(self):
        self.lines = []
        self.listener = lambda line_kind, text, seconds: self.lines.append((line_kind, text, seconds))
        step_logger.add_log_listener(self.listener)
        self.terminal = io.StringIO()

    def tearDown(self):
        step_logger.remove_log_listener(self.listener)

    def test_log_start_done_reach_the_listener_and_write_line_does_not(self):
        with redirect_stdout(self.terminal):
            step_logger.log('hello')
            begun = step_logger.start('clone')
            step_logger.done('clone', begun)
            step_logger.write_line('only on the terminal')
        self.assertEqual([(kind, text) for kind, text, _ in self.lines],
                         [(step_logger.LINE_MESSAGE, 'hello'), (step_logger.LINE_OPERATION_STARTED, 'clone'),
                          (step_logger.LINE_OPERATION_FINISHED, 'clone')])
        self.assertIsInstance(self.lines[2][2], float)
        printed = self.terminal.getvalue()
        for expected in ('hello', 'START clone', 'DONE clone', 'only on the terminal'):
            self.assertIn(expected, printed)

    def test_a_progress_block_that_raises_reports_operation_failed(self):
        with redirect_stdout(self.terminal), self.assertRaises(ValueError):
            with step_logger.progress('build site'):
                raise ValueError('boom')
        self.assertEqual([kind for kind, _, _ in self.lines],
                         [step_logger.LINE_OPERATION_STARTED, step_logger.LINE_OPERATION_FAILED])
        self.assertIn('FAILED build site', self.terminal.getvalue())

    def test_a_listener_that_raises_is_ignored_and_the_others_still_hear_the_line(self):
        def broken_listener(line_kind, text, seconds):
            raise RuntimeError('listener bug')

        step_logger.remove_log_listener(self.listener)
        step_logger.add_log_listener(broken_listener)
        step_logger.add_log_listener(self.listener)
        try:
            with redirect_stdout(self.terminal):
                step_logger.log('still logged')
        finally:
            step_logger.remove_log_listener(broken_listener)
        self.assertEqual(self.lines, [(step_logger.LINE_MESSAGE, 'still logged', None)])
        self.assertIn('still logged', self.terminal.getvalue())

    def test_a_listener_is_registered_once_and_can_be_removed(self):
        step_logger.add_log_listener(self.listener)
        self.assertEqual(step_logger.LOG_LISTENERS.count(self.listener), 1)
        step_logger.remove_log_listener(self.listener)
        step_logger.remove_log_listener(self.listener)   # removing twice is harmless
        with redirect_stdout(self.terminal):
            step_logger.log('nobody listens')
        self.assertEqual(self.lines, [])

    def test_logger_records_step_logger_lines_as_points_and_operation_spans(self):
        logger, sink = logger_with_memory_sink()
        logger.attach_to_step_logger()
        try:
            with redirect_stdout(self.terminal):
                step_logger.log('a note')
                begun = step_logger.start('onpage check: page_plan')
                step_logger.done('onpage check: page_plan', begun)
                with self.assertRaises(ValueError):
                    with step_logger.progress('render pages'):
                        raise ValueError('browser crashed')
                step_logger.done('never started', begun)
        finally:
            logger.close()
        with redirect_stdout(self.terminal):
            step_logger.log('after close')
        messages = events_of(sink, EVENT_POINT, PointKind.MESSAGE)
        self.assertEqual([event.message for event in messages], ['a note', 'DONE never started'])
        operations = events_of(sink, EVENT_FINISHED, SpanKind.OPERATION)
        self.assertEqual([(event.name, event.status) for event in operations],
                         [('onpage check: page_plan', STATUS_OK), ('render pages', STATUS_ERROR)])
        self.assertNotIn(logger.record_step_logger_line, step_logger.LOG_LISTENERS)


class LogSinkTests(unittest.TestCase):
    def test_jsonl_sink_appends_one_parseable_line_per_event(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'run-1' / RUN_LOG_FILE_NAME
            sink = JsonlFileLogSink(path)
            logger = AgentRunLogger('run-1', [sink], redactor=SecretRedactor(environment={}))
            with logger.span(SpanKind.TOOL_CALL, 'tool.method', input={'path': Path('a/b.txt'), 'text': 'café'}):
                pass
            self.assertEqual(len(path.read_text(encoding='utf-8').splitlines()), 2)   # flushed before close
            logger.close()
            sink.write(AgentRunEvent('run-1', 99, 't', EVENT_POINT, PointKind.MESSAGE, 'log'))   # after close: dropped
            second = JsonlFileLogSink(path)   # a later phase of the same run appends
            second.write(AgentRunEvent('run-1', 1, 't', EVENT_POINT, PointKind.MESSAGE, 'log', message='phase two'))
            second.close()
            lines = path.read_text(encoding='utf-8').splitlines()
            events = [AgentRunEvent.from_json_dict(json.loads(line)) for line in lines]
        self.assertEqual([event.event_type for event in events], [EVENT_STARTED, EVENT_FINISHED, EVENT_POINT])
        self.assertEqual(events[0].input, {'path': 'a/b.txt', 'text': 'café'})
        self.assertIn('café', lines[0])
        self.assertEqual(events[2].message, 'phase two')

    def test_console_sink_prints_nodes_tools_failed_models_and_evaluations_only(self):
        printed = []
        logger = AgentRunLogger('r', [ConsoleLogSink(print_line=printed.append)], redactor=SecretRedactor(environment={}))
        with logger.span(SpanKind.RUN, 'seo-pipeline'), logger.span(SpanKind.PIPELINE_STEP, 'keywords'):
            with logger.span(SpanKind.WORKFLOW_NODE, 'keyword_research.load'):
                logger.point(PointKind.MESSAGE, 'log', message='already printed by step_logger')
                logger.point(PointKind.VALIDATION_REJECTED, 'keyword:generate', message='bad')
            with self.assertRaises(ValueError):
                with logger.span(SpanKind.TOOL_CALL, 'content_writer.write'):
                    raise ValueError('rejected')
            good = logger.start_span(SpanKind.MODEL_CALL, 'onpage:page-plan', attributes={'model': 'provider/model-a'})
            logger.finish_span(good, output='text')
            bad = logger.start_span(SpanKind.MODEL_CALL, 'onpage:intent', attributes={'model': 'provider/model-a'})
            logger.finish_span(bad, status=STATUS_ERROR, error='TimeoutError: slow')
            with logger.span(SpanKind.OPERATION, 'operation printed by step_logger'):
                pass
            with logger.span(SpanKind.EVALUATION, 'pipeline_step_completion') as evaluation:
                evaluation.add_attributes(outcome='passed', score=1.0)
            logger.point(PointKind.TOOL_CALLS_SUPPRESSED, 'source_index.lines', message='40 more calls')
        self.assertEqual(printed[0], 'NODE  > keyword_research.load')
        self.assertRegex(printed[1], r'^NODE  < keyword_research\.load ok \(\d')
        self.assertEqual(printed[2], 'TOOL  > content_writer.write')
        self.assertRegex(printed[3], r'^TOOL  < content_writer\.write error \(.*\): ValueError: rejected$')
        self.assertEqual(printed[4], 'MODEL > onpage:page-plan (provider/model-a)')
        self.assertEqual(printed[5], 'MODEL > onpage:intent (provider/model-a)')
        self.assertRegex(printed[6], r'^MODEL < onpage:intent error \(.*\): TimeoutError: slow$')
        self.assertEqual(printed[7], 'EVAL  < pipeline_step_completion passed score=1.0')
        self.assertEqual(printed[8], 'NOTE  tool_calls_suppressed source_index.lines: 40 more calls')
        self.assertEqual(len(printed), 9)

    def test_base_sink_requires_write_and_has_a_default_close(self):
        sink = AgentRunLogSink()
        with self.assertRaises(NotImplementedError):
            sink.write(None)
        self.assertIsNone(sink.close())


class SecretRedactorTests(unittest.TestCase):
    def test_values_of_secret_named_variables_are_replaced_by_their_name(self):
        redactor = SecretRedactor(environment={'GITHUB_TOKEN': 'token-value-123', 'SEO_MARKET': 'us-english-market',
                                               'TINY_KEY': 'abc'})
        self.assertEqual(redactor.redact('clone with token-value-123 now'), 'clone with [REDACTED:GITHUB_TOKEN] now')
        self.assertEqual(redactor.redact('market us-english-market'), 'market us-english-market')   # not a secret name
        self.assertEqual(redactor.redact('abc stays'), 'abc stays')                                 # too short to be a secret

    def test_secret_word_must_be_a_whole_word_of_the_variable_name(self):
        redactor = SecretRedactor(environment={'SEO_KEYWORD_MARKET': 'united-states', 'OPENROUTER_MAX_TOKENS': '12000000',
                                               'GA4_CLIENT_SECRET': 'client-secret-1', 'openrouter_api_key': 'lower-case-key'})
        self.assertEqual(redactor.redact('market united-states, limit 12000000'), 'market united-states, limit 12000000')
        self.assertEqual(redactor.redact('client-secret-1 lower-case-key'),
                         '[REDACTED:GA4_CLIENT_SECRET] [REDACTED:openrouter_api_key]')

    def test_longer_secret_is_replaced_before_one_it_contains(self):
        redactor = SecretRedactor(environment={'A_KEY': 'abcdefgh', 'B_SECRET': 'abcdefgh-and-more'})
        self.assertEqual(redactor.redact('abcdefgh-and-more'), '[REDACTED:B_SECRET]')

    def test_well_known_token_shapes_are_replaced_without_the_environment(self):
        redactor = SecretRedactor(environment={})
        for secret in ('ghp_' + 'a1B2' * 6, 'github_pat_' + 'A1_b' * 6, 'sk-or-' + 'x9Y8' * 5, 'sk-lf-' + 'q1w2' * 5,
                       'pk-lf-' + 'e3r4' * 5, 'Bearer ' + 'abcd1234' * 3):
            with self.subTest(secret=secret[:8]):
                redacted = redactor.redact('before ' + secret + ' after')
                self.assertEqual(redacted, 'before ' + REDACTED + ' after')
                self.assertTrue(redactor.contains_secret(secret))
        self.assertFalse(redactor.contains_secret('an ordinary sentence about keys and tokens'))

    def test_nested_values_keys_and_extra_secrets(self):
        redactor = SecretRedactor(environment={'API_PASSWORD': 'hunter2-hunter2'}, extra_secrets=['literal-secret-1', 'no'])
        value = {'hunter2-hunter2': ['x literal-secret-1', ('hunter2-hunter2', 5)], 'count': 3, 'none': None}
        self.assertEqual(redactor.redact(value), {'[REDACTED:API_PASSWORD]': ['x ' + REDACTED, ['[REDACTED:API_PASSWORD]', 5]],
                                                  'count': 3, 'none': None})
        self.assertEqual(redactor.redact('no'), 'no')


@dataclass
class PageRecord:
    url: str
    words: int


class PayloadSummarizerTests(unittest.TestCase):
    def test_scalars(self):
        summarize = PayloadSummarizer(max_text_chars=5).summarize
        self.assertEqual(summarize('abcdefgh'), 'abcde... [+3 chars]')
        self.assertEqual(summarize('abc'), 'abc')
        self.assertEqual([summarize(value) for value in (None, True, 7, 1.5)], [None, True, 7, 1.5])
        self.assertEqual([summarize(float('nan')), summarize(float('inf'))], ['nan', 'inf'])
        self.assertEqual(summarize(b'12345678'), '<8 bytes>')
        self.assertEqual(summarize(Path('seo_reports') / 'a.json'), str(Path('seo_reports') / 'a.json'))
        self.assertEqual(summarize(PayloadSummarizerTests), '<type>')
        self.assertEqual(summarize(object()), '<object>')

    def test_containers_are_limited_in_width_and_depth(self):
        summarizer = PayloadSummarizer(max_items=2, max_depth=2)
        self.assertEqual(summarizer.summarize({'a': 1, 'b': 2, 'c': 3}), {'a': 1, 'b': 2, '...': '+1 more keys'})
        self.assertEqual(summarizer.summarize([1, 2, 3, 4]), [1, 2, '... +2 more items'])
        self.assertEqual(summarizer.summarize((1, 2)), [1, 2])
        self.assertEqual(summarizer.summarize({1: {'deep': {'deeper': 1}}, 2: [[5, 6]]}),
                         {'1': {'deep': '<dict with 1 keys>'}, '2': ['<list with 2 items>']})
        self.assertEqual(sorted(summarizer.summarize({'x', 'y'})), ['x', 'y'])

    def test_dataclass_becomes_a_dict_of_its_fields(self):
        self.assertEqual(PayloadSummarizer().summarize(PageRecord('/pricing', 420)), {'url': '/pricing', 'words': 420})

    def test_whole_result_is_cut_when_it_is_still_too_large(self):
        summary = PayloadSummarizer(max_text_chars=100, max_total_chars=120).summarize(['x' * 100, 'y' * 100, 'z' * 100])
        self.assertIsInstance(summary, str)
        self.assertTrue(summary.startswith('["xxxx'))
        self.assertRegex(summary, r'\.\.\. \[\+\d+ chars\]$')

    def test_summary_is_always_json_serializable(self):
        value = {'path': Path('a'), 'raw': b'x', 'set': {1}, 'object': object(), 'nan': float('nan'), 'record': PageRecord('/', 1)}
        json.dumps(PayloadSummarizer().summarize(value))


class ObservabilitySettingsTests(unittest.TestCase):
    def test_defaults_when_nothing_is_set(self):
        settings = ObservabilitySettings.from_environment({})
        self.assertTrue(settings.enabled and settings.console and settings.log_prompts)
        self.assertEqual((settings.payload_chars, settings.tool_call_limit), (DEFAULT_PAYLOAD_CHARS, DEFAULT_TOOL_CALL_LIMIT))
        self.assertEqual(settings.run_log_root, Path(tempfile.gettempdir()) / 'seo_agent_runs')
        self.assertRegex(settings.run_id, r'^\d{8}T\d{6}Z-[0-9a-f]{8}$')
        self.assertEqual(settings.run_dir, settings.run_log_root / settings.run_id)
        self.assertEqual(settings.run_log_path, settings.run_dir / RUN_LOG_FILE_NAME)

    def test_every_variable_is_read(self):
        settings = ObservabilitySettings.from_environment({
            'SEO_OBSERVABILITY': '0', 'SEO_RUN_ID': ' run-42 ', 'SEO_RUN_LOG_DIR': '/data/runs', 'SEO_RUN_LOG_CONSOLE': 'off',
            'SEO_RUN_LOG_PROMPTS': 'No', 'SEO_RUN_LOG_PAYLOAD_CHARS': '300', 'SEO_RUN_LOG_TOOL_CALL_LIMIT': '5'})
        self.assertEqual(settings, ObservabilitySettings(enabled=False, run_id='run-42', run_log_root=Path('/data/runs'),
                                                         console=False, log_prompts=False, payload_chars=300,
                                                         tool_call_limit=5))
        self.assertEqual(settings.run_log_path, Path('/data/runs/run-42') / RUN_LOG_FILE_NAME)

    def test_switches_treat_only_off_words_as_off_and_bad_numbers_fall_back(self):
        for value, expected in (('1', True), ('true', True), ('', True), ('  ', True), ('0', False), ('FALSE', False),
                                ('no', False), ('Off', False), ('anything else', True)):
            with self.subTest(value=value):
                self.assertEqual(ObservabilitySettings.from_environment({'SEO_OBSERVABILITY': value}).enabled, expected)
        for value in ('zero', '0', '-3', '', '2.5'):
            with self.subTest(number=value):
                settings = ObservabilitySettings.from_environment({'SEO_RUN_LOG_PAYLOAD_CHARS': value,
                                                                   'SEO_RUN_LOG_TOOL_CALL_LIMIT': value})
                self.assertEqual((settings.payload_chars, settings.tool_call_limit),
                                 (DEFAULT_PAYLOAD_CHARS, DEFAULT_TOOL_CALL_LIMIT))


if __name__ == '__main__':
    unittest.main()
