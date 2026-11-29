"""Langfuse adapter (external_service_clients/langfuse_tracing): settings, client factory, trace sink, score publisher.

Everything runs against FakeLangfuseClient (it records the calls the adapter makes): no network, no Langfuse server.
The last test class uses the REAL langfuse SDK classes with an in-memory span exporter, still without any network,
to prove that the methods and argument names the adapter uses exist in the installed SDK.
"""

from contextlib import contextmanager
import hashlib
import inspect
import json
import socket
import sys
import threading
import unittest
from unittest.mock import patch

from seo_agents.external_service_clients.langfuse_tracing.langfuse_client_factory import (LangfuseClientFactory,
                                                                                          ProcessLangfuseClients)
from seo_agents.external_service_clients.langfuse_tracing.langfuse_score_publisher import (LangfuseScorePublisher,
                                                                                           stable_score_id)
from seo_agents.external_service_clients.langfuse_tracing.langfuse_settings import LangfuseSettings
from seo_agents.external_service_clients.langfuse_tracing.langfuse_trace_sink import (LangfuseTraceSink,
                                                                                      generation_cost_details,
                                                                                      generation_usage_details)
from seo_agents.external_service_clients.langfuse_tracing.langfuse_trace_sink_factory import LangfuseTraceSinkFactory
from seo_agents.shared.observability.agent_run_event import PointKind, SpanKind
from seo_agents.shared.observability.agent_run_log_sinks import InMemoryLogSink
from seo_agents.shared.observability.agent_run_logger import AgentRunLogger

RUN_ID = '20261110T091502Z-3f9a1c2b'
CONFIGURED = {'LANGFUSE_PUBLIC_KEY': 'pk-lf-test', 'LANGFUSE_SECRET_KEY': 'sk-lf-test'}


# ---------------------------------------------------------------------- fakes
class TraceScopeRecorder:
    """Stands in for the SDK's propagate_attributes: remembers the attributes and which threads are inside it."""

    def __init__(self):
        self.calls = []
        self.inside = threading.local()

    @contextmanager
    def __call__(self, **attributes):
        self.calls.append(attributes)
        self.inside.depth = getattr(self.inside, 'depth', 0) + 1
        try:
            yield
        finally:
            self.inside.depth -= 1

    def is_active_on_this_thread(self):
        return getattr(self.inside, 'depth', 0) > 0


class FakeObservation:
    def __init__(self, client, parent, arguments, trace_context=None):
        self.client, self.parent, self.arguments, self.trace_context = client, parent, arguments, trace_context
        self.name, self.as_type = arguments['name'], arguments.get('as_type')
        self.children, self.events, self.updates, self.ended = [], [], [], False
        self.created_inside_trace_scope = client.scope.is_active_on_this_thread()
        self.thread_name = threading.current_thread().name
        with client.lock:
            client.observations.append(self)

    def start_observation(self, **arguments):
        child = FakeObservation(self.client, self, arguments)
        self.children.append(child)
        return child

    def create_event(self, **arguments):
        self.events.append({**arguments, 'inside_trace_scope': self.client.scope.is_active_on_this_thread()})

    def update(self, **arguments):
        self.updates.append(arguments)

    def end(self):
        self.ended = True

    @property
    def final(self):
        """Every update merged: what the observation looks like at the end."""
        merged = {}
        for update in self.updates:
            merged.update(update)
        return merged


class FakeLangfuseClient:
    """Records what the adapter asks the SDK to do."""

    def __init__(self):
        self.lock = threading.Lock()
        self.scope = TraceScopeRecorder()
        self.observations, self.trace_events, self.scores = [], [], []
        self.flushes = 0
        self.auth_checks = 0

    def create_trace_id(self, *, seed=None):
        return hashlib.sha256(seed.encode('utf-8')).digest()[:16].hex()   # the SDK's own formula

    def start_observation(self, *, trace_context=None, **arguments):
        return FakeObservation(self, None, arguments, trace_context)

    def create_event(self, *, trace_context=None, **arguments):
        self.trace_events.append({**arguments, 'trace_context': trace_context})

    def create_score(self, **arguments):
        self.scores.append(arguments)

    def flush(self):
        self.flushes += 1

    def auth_check(self):
        self.auth_checks += 1
        return True

    def get_trace_url(self, *, trace_id=None):
        return 'http://localhost:3000/project/p1/traces/' + trace_id

    def named(self, name):
        return [observation for observation in self.observations if observation.name == name]

    def one(self, name):
        (observation,) = self.named(name)
        return observation


class AlwaysFailingClient:
    """A client whose every SDK call raises (Langfuse misbehaving in every possible way)."""

    def create_trace_id(self, *, seed=None):
        return 'f' * 32

    def __getattr__(self, name):
        def fail(*arguments, **keywords):
            raise RuntimeError('langfuse is broken: ' + name)
        return fail


class FixedClientFactory:
    """A client factory that hands out one prepared client (or None)."""

    def __init__(self, client):
        self.client = client

    def create(self):
        return self.client

    def create_reachable(self):
        return self.client


def traced_logger(client=None, lines=None, attributes=None):
    """(logger, client, sink): a real AgentRunLogger writing into a LangfuseTraceSink over the fake client."""
    client = client or FakeLangfuseClient()
    scope = getattr(client, 'scope', None) or TraceScopeRecorder()
    sink = LangfuseTraceSink(client, RUN_ID, 'seo-pipeline', attributes, propagate_attributes=scope,
                             print_line=(lines if lines is not None else []).append)
    return AgentRunLogger(RUN_ID, [sink]), client, sink


# ---------------------------------------------------------------------- settings
class LangfuseSettingsTests(unittest.TestCase):
    def test_nothing_set_means_not_configured_with_local_defaults(self):
        settings = LangfuseSettings.from_environment({})
        self.assertFalse(settings.is_configured)
        self.assertEqual((settings.host, settings.tracing_environment, settings.release, settings.timeout_seconds),
                         ('http://localhost:3000', 'local', None, 5))

    def test_both_keys_are_needed_and_seo_langfuse_0_forces_it_off(self):
        self.assertTrue(LangfuseSettings.from_environment(CONFIGURED).is_configured)
        self.assertFalse(LangfuseSettings.from_environment({'LANGFUSE_PUBLIC_KEY': 'pk'}).is_configured)
        self.assertFalse(LangfuseSettings.from_environment({'LANGFUSE_SECRET_KEY': 'sk'}).is_configured)
        self.assertFalse(LangfuseSettings.from_environment({**CONFIGURED, 'LANGFUSE_SECRET_KEY': '   '}).is_configured)
        self.assertFalse(LangfuseSettings.from_environment({**CONFIGURED, 'SEO_LANGFUSE': '0'}).is_configured)
        self.assertTrue(LangfuseSettings.from_environment({**CONFIGURED, 'SEO_LANGFUSE': '1'}).is_configured)

    def test_host_base_url_environment_release_and_timeout_are_read(self):
        settings = LangfuseSettings.from_environment({
            **CONFIGURED, 'LANGFUSE_HOST': 'http://langfuse.internal:3000/', 'LANGFUSE_TRACING_ENVIRONMENT': 'Staging',
            'LANGFUSE_RELEASE': ' abc123 ', 'LANGFUSE_TIMEOUT_SECONDS': '12'})
        self.assertEqual(settings.host, 'http://langfuse.internal:3000')    # no trailing slash: the SDK appends paths
        self.assertEqual((settings.tracing_environment, settings.release, settings.timeout_seconds),
                         ('staging', 'abc123', 12))
        both = LangfuseSettings.from_environment({'LANGFUSE_HOST': 'http://a:1', 'LANGFUSE_BASE_URL': 'http://b:2'})
        self.assertEqual(both.host, 'http://b:2')                           # the SDK's own precedence
        self.assertEqual(LangfuseSettings.from_environment({'LANGFUSE_TIMEOUT': '9'}).timeout_seconds, 9)

    def test_malformed_values_fall_back_to_defaults_and_never_raise(self):
        settings = LangfuseSettings.from_environment({'LANGFUSE_TRACING_ENVIRONMENT': 'langfuse prod!',
                                                      'LANGFUSE_TIMEOUT_SECONDS': 'soon'})
        self.assertEqual((settings.tracing_environment, settings.timeout_seconds), ('local', 5))

    def test_the_secret_key_is_never_printed(self):
        settings = LangfuseSettings.from_environment({**CONFIGURED, 'LANGFUSE_SECRET_KEY': 'sk-lf-very-secret'})
        self.assertNotIn('sk-lf-very-secret', repr(settings))
        self.assertNotIn('sk-lf-very-secret', str(settings))


# ---------------------------------------------------------------------- client factory
class LangfuseClientFactoryTests(unittest.TestCase):
    def setUp(self):
        self.settings = LangfuseSettings.from_environment(CONFIGURED)
        self.process_clients = ProcessLangfuseClients()     # a private cache: tests never touch the process-wide one
        self.lines = []
        patcher = patch('seo_agents.external_service_clients.langfuse_tracing.langfuse_client_factory.write_line',
                        self.lines.append)
        patcher.start()
        self.addCleanup(patcher.stop)

    def factory(self, settings=None):
        return LangfuseClientFactory(settings or self.settings, self.process_clients)

    def test_not_configured_creates_nothing_and_never_imports_the_sdk(self):
        with patch.dict(sys.modules, {'langfuse': None}):   # importing langfuse would now raise ImportError
            self.assertIsNone(self.factory(LangfuseSettings.from_environment({})).create())
            self.assertIsNone(self.factory(LangfuseSettings.from_environment({})).create_reachable())
        self.assertEqual(self.lines, [])

    def test_one_client_per_process_built_from_the_settings(self):
        built = []

        class RecordingLangfuse:
            def __init__(self, **arguments):
                built.append(arguments)

        with patch('langfuse.Langfuse', RecordingLangfuse):
            first, second = self.factory().create(), self.factory().create()
        self.assertIs(first, second)
        self.assertEqual(len(built), 1)
        arguments = built[0]
        self.assertEqual((arguments['public_key'], arguments['secret_key'], arguments['base_url'],
                          arguments['environment'], arguments['timeout']),
                         ('pk-lf-test', 'sk-lf-test', 'http://localhost:3000', 'local', 5))
        # its own tracer provider, so Langfuse never becomes the process-wide OpenTelemetry provider
        self.assertEqual(type(arguments['tracer_provider']).__name__, 'TracerProvider')

    def test_missing_sdk_is_one_warning_and_none(self):
        with patch.dict(sys.modules, {'langfuse': None}):
            self.assertIsNone(self.factory().create())
            self.assertIsNone(self.factory().create())
        self.assertEqual(len(self.lines), 1)
        self.assertIn('could not be built', self.lines[0])
        self.assertNotIn('sk-lf-test', self.lines[0])

    def test_reachable_asks_the_server_once_per_process(self):
        client = FakeLangfuseClient()
        self.process_clients.clients[self.settings] = client
        self.assertIs(self.factory().create_reachable(), client)
        self.assertIs(self.factory().create_reachable(), client)
        self.assertEqual(client.auth_checks, 1)
        self.assertEqual(self.lines, [])

    def test_unreachable_server_or_rejected_keys_is_none_after_one_warning(self):
        for auth_check, expected in ((lambda: (_ for _ in ()).throw(ConnectionError('refused')), 'ConnectionError: refused'),
                                     (lambda: False, 'the API keys were not accepted')):
            with self.subTest(expected=expected):
                self.process_clients.reset()
                del self.lines[:]
                client = FakeLangfuseClient()
                client.auth_check = auth_check
                self.process_clients.clients[self.settings] = client
                self.assertIsNone(self.factory().create_reachable())
                self.assertIsNone(self.factory().create_reachable())
                self.assertIs(self.factory().create(), client)      # create() itself never asks the server
                self.assertEqual(len(self.lines), 1)
                self.assertIn(expected, self.lines[0])
                self.assertIn('http://localhost:3000', self.lines[0])


# ---------------------------------------------------------------------- trace sink: events -> observations
class LangfuseTraceSinkMappingTests(unittest.TestCase):
    def test_a_run_becomes_one_trace_with_the_run_log_tree(self):
        logger, client, sink = traced_logger()
        with logger.span(SpanKind.RUN, 'seo-pipeline', attributes={'phase': 'analyze', 'github_url': 'https://github.com/a/b'}):
            with logger.span(SpanKind.PIPELINE_STEP, 'keywords', attributes={'label': '4/8 keyword research'}):
                with logger.span(SpanKind.WORKFLOW_NODE, 'keyword_research.load',
                                 attributes={'workflow': 'keyword_research', 'node': 'load'}):
                    with logger.span(SpanKind.TOOL_CALL, 'content_writer.write', input={'skill': 'page-plan'}) as tool:
                        tool.set_output({'attempts': 2})
                    with logger.span(SpanKind.OPERATION, 'reading site model'):
                        pass
            with logger.span(SpanKind.EVALUATION, 'pipeline_step_completion', attributes={'outcome': 'passed'}):
                pass

        run = client.one('seo-pipeline')
        self.assertEqual(run.trace_context, {'trace_id': sink.trace_id})    # the root hangs directly under the trace
        self.assertIsNone(run.parent)
        types = {observation.name: observation.as_type for observation in client.observations}
        self.assertEqual(types, {'seo-pipeline': 'agent', 'keywords': 'chain', 'keyword_research.load': 'chain',
                                 'content_writer.write': 'tool', 'reading site model': 'span',
                                 'pipeline_step_completion': 'evaluator'})
        step, node, tool = client.one('keywords'), client.one('keyword_research.load'), client.one('content_writer.write')
        self.assertIs(step.parent, run)
        self.assertIs(node.parent, step)
        self.assertIs(tool.parent, node)
        self.assertIs(client.one('reading site model').parent, node)
        self.assertIs(client.one('pipeline_step_completion').parent, run)
        self.assertEqual(tool.arguments['input'], {'skill': 'page-plan'})
        self.assertEqual(tool.final['output'], {'attempts': 2})
        self.assertEqual(node.arguments['metadata']['workflow'], 'keyword_research')
        self.assertEqual(step.arguments['metadata']['kind'], 'pipeline_step')
        self.assertEqual(tool.arguments['metadata']['stage'], 'keywords')
        self.assertTrue(all(observation.ended for observation in client.observations))
        self.assertEqual(sink.observations, {})                             # nothing is kept once it finished

    def test_trace_id_name_session_and_tags_come_from_the_run(self):
        logger, client, sink = traced_logger()
        with logger.span(SpanKind.RUN, 'seo-pipeline', attributes={'phase': 'analyze'}):
            with logger.span(SpanKind.TOOL_CALL, 'a.b'):
                logger.point(PointKind.MESSAGE, 'log', message='hello')
        self.assertEqual(sink.trace_id, hashlib.sha256(RUN_ID.encode()).digest()[:16].hex())
        self.assertEqual(len(sink.trace_id), 32)
        self.assertTrue(all(observation.created_inside_trace_scope for observation in client.observations))
        self.assertEqual(len(client.scope.calls), 3)                        # run, tool call, the point
        for scope in client.scope.calls:
            self.assertEqual(scope, {'trace_name': 'seo-pipeline', 'session_id': RUN_ID, 'tags': ['seo-agents', 'analyze']})

    def test_the_phase_tag_can_also_come_from_the_factory_attributes(self):
        sink = LangfuseTraceSink(FakeLangfuseClient(), RUN_ID, 'keyword_research cli', {'phase': 'cli'},
                                 propagate_attributes=TraceScopeRecorder())
        self.assertEqual(sink.tags, ['seo-agents', 'cli'])
        self.assertEqual(LangfuseTraceSink(FakeLangfuseClient(), RUN_ID, 'x', None,
                                           propagate_attributes=TraceScopeRecorder()).tags, ['seo-agents'])

    def test_a_model_call_is_a_generation_with_tokens_and_cost(self):
        logger, client, _ = traced_logger()
        messages = [{'role': 'user', 'content': 'write a title'}]
        handle = logger.start_span(SpanKind.MODEL_CALL, 'onpage:page-plan', input=messages,
                                   attributes={'model': 'anthropic/claude-sonnet-5.5', 'tier': 'mid'})
        logger.finish_span(handle, output='A better title', attributes={
            'input_tokens': 1000, 'output_tokens': 200, 'cached_input_tokens': 600, 'cost_usd': 0.0042,
            'finish_reason': 'stop'})
        generation = client.one('onpage:page-plan')
        self.assertEqual(generation.as_type, 'generation')
        self.assertEqual(generation.arguments['model'], 'anthropic/claude-sonnet-5.5')
        self.assertEqual(generation.arguments['input'], messages)
        self.assertEqual(generation.final['output'], 'A better title')
        # input_tokens includes the cached ones; Langfuse sums the keys, so 'input' is the uncached part
        self.assertEqual(generation.final['usage_details'], {'input': 400, 'input_cache_read': 600, 'output': 200,
                                                              'total': 1200})
        self.assertEqual(generation.final['cost_details'], {'total': 0.0042})
        self.assertEqual(generation.final['metadata']['finish_reason'], 'stop')
        self.assertNotIn('level', generation.final)
        self.assertTrue(generation.ended)

    def test_usage_and_cost_are_left_out_when_the_call_reported_none(self):
        self.assertEqual(generation_usage_details({}), {})
        self.assertEqual(generation_usage_details({'input_tokens': 'many', 'output_tokens': True}), {})
        self.assertEqual(generation_usage_details({'input_tokens': 10, 'output_tokens': 5}),
                         {'input': 10, 'output': 5, 'total': 15})
        self.assertEqual(generation_usage_details({'output_tokens': 5}), {'input': 0, 'output': 5, 'total': 5})
        self.assertEqual(generation_cost_details({}), {})
        self.assertEqual(generation_cost_details({'cost_usd': None}), {})
        self.assertEqual(generation_cost_details({'cost_usd': 0}), {'total': 0.0})
        logger, client, _ = traced_logger()
        logger.finish_span(logger.start_span(SpanKind.MODEL_CALL, 'm', attributes={'model': 'x'}))
        self.assertNotIn('usage_details', client.one('m').final)
        self.assertNotIn('cost_details', client.one('m').final)

    def test_a_failed_span_is_level_error_with_the_error_text(self):
        logger, client, _ = traced_logger()
        with self.assertRaises(ValueError):
            with logger.span(SpanKind.TOOL_CALL, 'link_checker.check'):
                raise ValueError('host unreachable')
        tool = client.one('link_checker.check')
        self.assertEqual(tool.final['level'], 'ERROR')
        self.assertEqual(tool.final['status_message'], 'ValueError: host unreachable')
        self.assertEqual(tool.final['metadata']['status'], 'error')
        self.assertTrue(tool.ended)

    def test_a_skipped_span_says_why_without_being_an_error(self):
        logger, client, _ = traced_logger()
        with logger.span(SpanKind.PIPELINE_STEP, 'offpage') as step:
            step.mark_skipped('no site url')
        self.assertNotIn('level', client.one('offpage').final)
        self.assertEqual(client.one('offpage').final['status_message'], 'skipped: no site url')

    def test_a_span_whose_parent_was_never_seen_attaches_to_the_trace(self):
        logger, client, sink = traced_logger()
        handle = logger.start_span(SpanKind.TOOL_CALL, 'late.tool', parent_span_id='0123456789abcdef')
        logger.finish_span(handle)
        tool = client.one('late.tool')
        self.assertIsNone(tool.parent)
        self.assertEqual(tool.trace_context, {'trace_id': sink.trace_id})
        self.assertTrue(tool.ended)

    def test_a_finished_event_without_its_start_is_ignored(self):
        logger, client, sink = traced_logger()
        handle = logger.start_span(SpanKind.TOOL_CALL, 'a.b')
        sink.observations.clear()                    # as if the span had started before this sink existed
        logger.finish_span(handle)
        self.assertEqual(client.one('a.b').updates, [])

    def test_points_become_events_on_their_span(self):
        logger, client, sink = traced_logger()
        with logger.span(SpanKind.PIPELINE_STEP, 'onpage'):
            logger.point(PointKind.VALIDATION_REJECTED, 'onpage:page-plan', message='title too long',
                         attributes={'writer': 'onpage', 'attempt': 1})
            logger.point(PointKind.PROVIDER_ERROR, 'openrouter', message='timeout', attributes={'error_kind': 'transport'})
            logger.point(PointKind.STEP_ERROR, 'keywords', attributes={'error': 'ValueError: no pages'})
            logger.point(PointKind.TOOL_CALLS_SUPPRESSED, 'a.b', attributes={'suppressed_calls': 40})
            logger.point(PointKind.MESSAGE, 'log', message='wrote 12 files')
        events = {event['name']: event for event in client.one('onpage').events}
        self.assertEqual(events['onpage:page-plan']['level'], 'WARNING')
        self.assertEqual(events['onpage:page-plan']['status_message'], 'title too long')
        self.assertEqual(events['onpage:page-plan']['metadata']['attempt'], 1)
        self.assertEqual(events['openrouter']['level'], 'WARNING')
        self.assertEqual((events['keywords']['level'], events['keywords']['status_message']),
                         ('WARNING', 'ValueError: no pages'))
        self.assertIsNone(events['a.b']['level'])
        self.assertEqual(events['a.b']['metadata']['suppressed_calls'], 40)
        # a plain log line is kept cheap: its text and nothing else
        self.assertEqual((events['log']['level'], events['log']['status_message'], events['log']['metadata']),
                         (None, 'wrote 12 files', None))
        self.assertTrue(all(event['inside_trace_scope'] for event in events.values()))
        self.assertEqual(client.trace_events, [])

    def test_a_point_outside_any_span_attaches_to_the_trace(self):
        logger, client, sink = traced_logger()
        logger.point(PointKind.MESSAGE, 'log', message='before the run span')
        self.assertEqual(client.trace_events, [{'name': 'log', 'level': None, 'status_message': 'before the run span',
                                                'metadata': None, 'trace_context': {'trace_id': sink.trace_id}}])


# ---------------------------------------------------------------------- trace sink: threads, close, failures
class LangfuseTraceSinkRobustnessTests(unittest.TestCase):
    def test_events_from_many_threads_keep_their_parent_and_trace_attributes(self):
        logger, client, sink = traced_logger()
        calls_per_thread, thread_count = 25, 8

        def worker(index):
            for call in range(calls_per_thread):
                with logger.span(SpanKind.TOOL_CALL, 'pool.tool', input={'thread': index, 'call': call}):
                    logger.point(PointKind.MESSAGE, 'log', message='working')

        with logger.span(SpanKind.RUN, 'seo-pipeline', attributes={'phase': 'analyze'}):
            with logger.span(SpanKind.PIPELINE_STEP, 'explore'):
                threads = [threading.Thread(target=worker, args=(index,), name='pool-' + str(index))
                           for index in range(thread_count)]
                for thread in threads:
                    thread.start()
                for thread in threads:
                    thread.join()
        step, tools = client.one('explore'), client.named('pool.tool')
        self.assertEqual(len(tools), calls_per_thread * thread_count)
        self.assertEqual({tool.thread_name for tool in tools}, {'pool-' + str(index) for index in range(thread_count)})
        self.assertTrue(all(tool.parent is step for tool in tools))     # a pool thread's span hangs under the step
        self.assertTrue(all(tool.created_inside_trace_scope and tool.ended for tool in tools))
        self.assertTrue(all(len(tool.events) == 1 and tool.events[0]['inside_trace_scope'] for tool in tools))
        self.assertEqual(sink.observations, {})

    def test_close_ends_what_is_still_open_and_flushes(self):
        logger, client, sink = traced_logger()
        logger.start_span(SpanKind.RUN, 'seo-pipeline', attributes={'phase': 'analyze'})
        logger.start_span(SpanKind.PIPELINE_STEP, 'explore')
        finished = logger.start_span(SpanKind.TOOL_CALL, 'done.tool')
        logger.finish_span(finished)
        logger.close()
        for name in ('seo-pipeline', 'explore'):
            observation = client.one(name)
            self.assertTrue(observation.ended)
            self.assertEqual(observation.final['level'], 'WARNING')
            self.assertIn('unfinished', observation.final['status_message'])
        self.assertNotIn('level', client.one('done.tool').final)
        self.assertEqual(client.flushes, 1)
        sink.close()                                                    # closing twice does nothing more
        self.assertEqual(client.flushes, 1)
        logger.start_span(SpanKind.TOOL_CALL, 'after.close')            # an event after close() is dropped
        self.assertEqual(client.named('after.close'), [])

    def test_a_client_that_raises_everywhere_is_one_warning_and_the_run_log_is_complete(self):
        lines, memory = [], InMemoryLogSink()
        logger, _, sink = traced_logger(client=AlwaysFailingClient(), lines=lines)
        logger.add_sink(memory)
        with self.assertRaises(KeyError):                               # the agent's own error still propagates
            with logger.span(SpanKind.RUN, 'seo-pipeline', attributes={'phase': 'analyze'}):
                with logger.span(SpanKind.TOOL_CALL, 'a.b'):
                    logger.point(PointKind.VALIDATION_REJECTED, 'x', message='no')
                handle = logger.start_span(SpanKind.MODEL_CALL, 'm', attributes={'model': 'x'})
                logger.finish_span(handle, attributes={'input_tokens': 1})
                raise KeyError('agent bug')
        logger.close()
        self.assertEqual(len(lines), 1)
        self.assertIn('Langfuse tracing failed', lines[0])
        self.assertIn('RuntimeError: langfuse is broken', lines[0])
        self.assertEqual(logger.failed_sinks, set())                    # the sink never let an exception out
        self.assertEqual(len(memory.events), 7)                         # 3 spans x (started + finished) + 1 point

    def test_one_failing_update_still_ends_the_observation(self):
        logger, client, _ = traced_logger(lines=[])
        handle = logger.start_span(SpanKind.TOOL_CALL, 'a.b')
        observation = client.one('a.b')
        observation.update = lambda **arguments: (_ for _ in ()).throw(RuntimeError('cannot serialise'))
        logger.finish_span(handle)
        self.assertTrue(observation.ended)


# ---------------------------------------------------------------------- sink factory
class LangfuseTraceSinkFactoryTests(unittest.TestCase):
    def setUp(self):
        self.lines = []
        patcher = patch('seo_agents.external_service_clients.langfuse_tracing.langfuse_trace_sink_factory.write_line',
                        self.lines.append)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_not_configured_returns_none_silently_without_asking_for_a_client(self):
        class ForbiddenClientFactory:
            def create_reachable(self):
                raise AssertionError('no client may be requested when Langfuse is not configured')

        factory = LangfuseTraceSinkFactory(LangfuseSettings.from_environment({}), ForbiddenClientFactory())
        self.assertIsNone(factory.create(RUN_ID, 'seo-pipeline', {'phase': 'analyze'}))
        self.assertEqual(self.lines, [])

    def test_configured_and_reachable_returns_the_sink_of_the_run(self):
        client = FakeLangfuseClient()
        with patch('seo_agents.external_service_clients.langfuse_tracing.langfuse_trace_sink.sdk_propagate_attributes',
                   return_value=client.scope):
            sink = LangfuseTraceSinkFactory(LangfuseSettings.from_environment(CONFIGURED),
                                            FixedClientFactory(client)).create(RUN_ID, 'seo-pipeline', {'phase': 'cli'})
        self.assertIsInstance(sink, LangfuseTraceSink)
        self.assertEqual((sink.run_id, sink.run_name, sink.tags), (RUN_ID, 'seo-pipeline', ['seo-agents', 'cli']))
        self.assertEqual(len(self.lines), 1)
        self.assertIn(sink.trace_id, self.lines[0])

    def test_unreachable_server_returns_none(self):
        factory = LangfuseTraceSinkFactory(LangfuseSettings.from_environment(CONFIGURED), FixedClientFactory(None))
        self.assertIsNone(factory.create(RUN_ID, 'seo-pipeline'))

    def test_a_failure_while_building_the_sink_is_one_warning_and_none(self):
        class ExplodingClientFactory:
            def create_reachable(self):
                raise RuntimeError('sdk exploded')

        factory = LangfuseTraceSinkFactory(LangfuseSettings.from_environment(CONFIGURED), ExplodingClientFactory())
        self.assertIsNone(factory.create(RUN_ID, 'seo-pipeline'))
        self.assertEqual(len(self.lines), 1)
        self.assertIn('RuntimeError: sdk exploded', self.lines[0])


# ---------------------------------------------------------------------- score publisher
SCORES = [
    {'name': 'pipeline_step_completion', 'value': 0.75, 'data_type': 'NUMERIC', 'comment': 'bundle step missing',
     'metadata': {'category': 'trajectory'}},
    {'name': 'report_schema_valid', 'value': True, 'data_type': 'BOOLEAN', 'comment': None, 'metadata': None},
    {'name': 'overall_outcome', 'value': 'passed', 'data_type': 'CATEGORICAL'},
]


class LangfuseScorePublisherTests(unittest.TestCase):
    def setUp(self):
        self.lines = []
        patcher = patch('seo_agents.external_service_clients.langfuse_tracing.langfuse_score_publisher.write_line',
                        self.lines.append)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.client = FakeLangfuseClient()
        self.publisher = LangfuseScorePublisher(LangfuseSettings.from_environment(CONFIGURED),
                                                FixedClientFactory(self.client))

    def test_every_score_is_sent_to_the_trace_of_the_run_then_flushed(self):
        self.assertTrue(self.publisher.is_configured())
        self.assertEqual(self.publisher.publish(RUN_ID, SCORES), 3)
        self.assertEqual(self.client.flushes, 1)
        trace_id = LangfuseTraceSink(self.client, RUN_ID, 'x', propagate_attributes=TraceScopeRecorder()).trace_id
        self.assertEqual({score['trace_id'] for score in self.client.scores}, {trace_id})   # sink and publisher agree
        numeric, boolean, categorical = self.client.scores
        self.assertEqual((numeric['name'], numeric['value'], numeric['data_type'], numeric['comment'], numeric['metadata']),
                         ('pipeline_step_completion', 0.75, 'NUMERIC', 'bundle step missing', {'category': 'trajectory'}))
        self.assertEqual((boolean['value'], boolean['data_type']), (1.0, 'BOOLEAN'))
        self.assertEqual((categorical['value'], categorical['data_type']), ('passed', 'CATEGORICAL'))

    def test_the_data_type_is_guessed_from_the_value_when_absent(self):
        self.publisher.publish(RUN_ID, [{'name': 'a', 'value': 0.5}, {'name': 'b', 'value': False},
                                        {'name': 'c', 'value': 'good'}, {'name': 'd', 'value': 1, 'data_type': 'numeric'}])
        self.assertEqual([(score['value'], score['data_type']) for score in self.client.scores],
                         [(0.5, 'NUMERIC'), (0.0, 'BOOLEAN'), ('good', 'CATEGORICAL'), (1.0, 'NUMERIC')])

    def test_publishing_twice_reuses_the_score_ids_so_langfuse_overwrites(self):
        self.publisher.publish(RUN_ID, SCORES)
        self.publisher.publish(RUN_ID, SCORES)
        first, second = self.client.scores[:3], self.client.scores[3:]
        self.assertEqual([score['score_id'] for score in first], [score['score_id'] for score in second])
        self.assertEqual(len({score['score_id'] for score in first}), 3)
        self.assertNotEqual(stable_score_id(RUN_ID, 'a'), stable_score_id('another-run', 'a'))

    def test_an_unusable_score_is_skipped_and_the_others_still_count(self):
        scores = [{'name': 'ok', 'value': 1.0}, {'value': 0.2}, {'name': 'no value'}, 'not a dict',
                  {'name': 'text as number', 'value': 'high', 'data_type': 'NUMERIC'}, {'name': 'also ok', 'value': 0}]
        self.assertEqual(self.publisher.publish(RUN_ID, iter(scores)), 2)
        self.assertEqual([score['name'] for score in self.client.scores], ['ok', 'also ok'])
        self.assertEqual(len(self.lines), 1)                               # one warning for all of them

    def test_not_configured_or_unreachable_publishes_nothing(self):
        off = LangfuseScorePublisher(LangfuseSettings.from_environment({}), FixedClientFactory(None))
        self.assertFalse(off.is_configured())
        self.assertEqual(off.publish(RUN_ID, SCORES), 0)
        self.assertIsNone(off.trace_url(RUN_ID))
        self.assertEqual(self.lines, [])

    def test_a_broken_client_never_raises(self):
        broken = LangfuseScorePublisher(LangfuseSettings.from_environment(CONFIGURED),
                                        FixedClientFactory(AlwaysFailingClient()))
        self.assertEqual(broken.publish(RUN_ID, SCORES), 0)
        self.assertIsNone(broken.trace_url(RUN_ID))
        self.assertEqual(len(self.lines), 1)

        class ExplodingClientFactory:
            def create_reachable(self):
                raise RuntimeError('sdk exploded')

        exploding = LangfuseScorePublisher(LangfuseSettings.from_environment(CONFIGURED), ExplodingClientFactory())
        self.assertEqual(exploding.publish(RUN_ID, SCORES), 0)
        self.assertIsNone(exploding.trace_url(RUN_ID))

    def test_trace_url_points_at_the_trace_of_the_run(self):
        self.assertEqual(self.publisher.trace_url(RUN_ID),
                         'http://localhost:3000/project/p1/traces/' + self.client.create_trace_id(seed=RUN_ID))


# ---------------------------------------------------------------------- the real SDK, fully offline
class RealLangfuseSdkOfflineTests(unittest.TestCase):
    """The adapter against the installed `langfuse` classes. Spans go to an in-memory exporter instead of a server,
    and every socket connection attempt is recorded and must stay at zero."""

    @classmethod
    def setUpClass(cls):
        from langfuse import Langfuse
        from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter

        cls.connections = []

        def recording_connect(sock, address):
            cls.connections.append(address)
            raise AssertionError('no network I/O is allowed in this test: ' + repr(address))

        cls.connect_patch = patch.object(socket.socket, 'connect', recording_connect)
        cls.connect_patch.start()
        cls.exporter = InMemorySpanExporter()
        settings = LangfuseSettings.from_environment({'LANGFUSE_PUBLIC_KEY': 'pk-lf-offline-sdk-test',
                                                      'LANGFUSE_SECRET_KEY': 'sk-lf-offline-sdk-test',
                                                      'LANGFUSE_HOST': 'http://127.0.0.1:9'})
        # exactly the arguments the factory passes, plus the in-memory exporter that replaces the HTTP one
        cls.client = Langfuse(**LangfuseClientFactory(settings, ProcessLangfuseClients()).client_arguments(),
                              span_exporter=cls.exporter)
        cls.Langfuse = Langfuse

    @classmethod
    def tearDownClass(cls):
        cls.client.shutdown()                       # flushes once more; still nothing may reach the network
        cls.connect_patch.stop()
        assert cls.connections == [], cls.connections

    def run_through_the_sink(self, run_id):
        sink = LangfuseTraceSink(self.client, run_id, 'seo-pipeline', {'phase': 'analyze'})   # the real propagate_attributes
        lines = []
        sink.print_line = lines.append
        logger = AgentRunLogger(run_id, [sink])

        def worker(index):
            with logger.span(SpanKind.TOOL_CALL, 'pool.tool-' + str(index), input={'index': index}):
                logger.point(PointKind.VALIDATION_REJECTED, 'pool.rejected-' + str(index), message='try again')

        with logger.span(SpanKind.RUN, 'seo-pipeline', attributes={'phase': 'analyze', 'github_url': 'https://github.com/a/b'}):
            with logger.span(SpanKind.PIPELINE_STEP, 'onpage', attributes={'label': '5/8 on-page'}):
                handle = logger.start_span(SpanKind.MODEL_CALL, 'onpage:page-plan', input=[{'role': 'user', 'content': 'hi'}],
                                           attributes={'model': 'anthropic/claude-sonnet-5.5'})
                logger.finish_span(handle, output='a title', attributes={'input_tokens': 1000, 'output_tokens': 200,
                                                                         'cached_input_tokens': 600, 'cost_usd': 0.0042})
                threads = [threading.Thread(target=worker, args=(index,)) for index in range(4)]
                for thread in threads:
                    thread.start()
                for thread in threads:
                    thread.join()
                try:
                    with logger.span(SpanKind.TOOL_CALL, 'failing.tool'):
                        raise ValueError('boom')
                except ValueError:
                    pass
                logger.point(PointKind.MESSAGE, 'log', message='wrote 3 files')
            with logger.span(SpanKind.EVALUATION, 'pipeline_step_completion', attributes={'outcome': 'passed', 'score': 1.0}):
                pass
            logger.start_span(SpanKind.OPERATION, 'never finished')
        logger.close()                                                   # ends the open observation and flushes
        self.assertEqual(lines, [], 'the SDK rejected a call the sink makes')
        spans = {span.name: span for span in self.exporter.get_finished_spans()
                 if format(span.context.trace_id, '032x') == sink.trace_id}
        return sink, spans

    def test_the_sink_produces_one_complete_trace_with_the_installed_sdk(self):
        run_id = '20261110T101010Z-offline1'
        sink, spans = self.run_through_the_sink(run_id)
        self.assertEqual(sink.trace_id, self.Langfuse.create_trace_id(seed=run_id))
        expected = {'seo-pipeline', 'onpage', 'onpage:page-plan', 'failing.tool', 'log', 'pipeline_step_completion',
                    'never finished'} | {'pool.tool-' + str(i) for i in range(4)} | {'pool.rejected-' + str(i) for i in range(4)}
        self.assertEqual(set(spans), expected)

        def attribute(name, key):
            return spans[name].attributes.get(key)

        def span_id(name):
            return spans[name].context.span_id

        types = {name: attribute(name, 'langfuse.observation.type') for name in spans}
        self.assertEqual((types['seo-pipeline'], types['onpage'], types['onpage:page-plan'], types['failing.tool'],
                          types['pipeline_step_completion'], types['never finished'], types['log'], types['pool.tool-0'],
                          types['pool.rejected-0']),
                         ('agent', 'chain', 'generation', 'tool', 'evaluator', 'span', 'event', 'tool', 'event'))
        # the tree of the run log, also for spans created on other threads
        self.assertEqual(spans['onpage'].parent.span_id, span_id('seo-pipeline'))
        self.assertEqual(spans['onpage:page-plan'].parent.span_id, span_id('onpage'))
        self.assertEqual(spans['pipeline_step_completion'].parent.span_id, span_id('seo-pipeline'))
        for index in range(4):
            self.assertEqual(spans['pool.tool-' + str(index)].parent.span_id, span_id('onpage'))
            self.assertEqual(spans['pool.rejected-' + str(index)].parent.span_id, span_id('pool.tool-' + str(index)))
            self.assertEqual(attribute('pool.rejected-' + str(index), 'langfuse.observation.level'), 'WARNING')
        # every observation carries the trace name, the session id, the tags and the environment, whatever its thread
        for name, span in spans.items():
            self.assertEqual(span.attributes.get('langfuse.trace.name'), 'seo-pipeline', name)
            self.assertEqual(span.attributes.get('session.id'), run_id, name)
            self.assertEqual(list(span.attributes.get('langfuse.trace.tags')), ['seo-agents', 'analyze'], name)
            self.assertEqual(span.attributes.get('langfuse.environment'), 'local', name)
        # the generation: model, tokens, cost
        self.assertEqual(attribute('onpage:page-plan', 'langfuse.observation.model.name'), 'anthropic/claude-sonnet-5.5')
        self.assertEqual(json.loads(attribute('onpage:page-plan', 'langfuse.observation.usage_details')),
                         {'input': 400, 'input_cache_read': 600, 'output': 200, 'total': 1200})
        self.assertEqual(json.loads(attribute('onpage:page-plan', 'langfuse.observation.cost_details')), {'total': 0.0042})
        self.assertEqual(attribute('onpage:page-plan', 'langfuse.observation.output'), 'a title')
        # a failure, a metadata value, an unfinished observation
        self.assertEqual(attribute('failing.tool', 'langfuse.observation.level'), 'ERROR')
        self.assertEqual(attribute('failing.tool', 'langfuse.observation.status_message'), 'ValueError: boom')
        self.assertEqual(json.loads(attribute('onpage', 'langfuse.observation.metadata.label')), '5/8 on-page')
        self.assertEqual(attribute('never finished', 'langfuse.observation.level'), 'WARNING')
        self.assertEqual(attribute('log', 'langfuse.observation.status_message'), 'wrote 3 files')
        self.assertEqual(self.connections, [])

    def test_a_second_process_joining_the_run_lands_in_the_same_trace(self):
        run_id = '20261110T111111Z-offline2'
        first, _ = self.run_through_the_sink(run_id)
        publish_phase = LangfuseTraceSink(self.client, run_id, 'seo-pipeline', {'phase': 'publish'})
        logger = AgentRunLogger(run_id, [publish_phase])
        with logger.span(SpanKind.RUN, 'seo-pipeline', attributes={'phase': 'publish'}):
            pass
        logger.close()
        self.assertEqual(publish_phase.trace_id, first.trace_id)
        roots = [span for span in self.exporter.get_finished_spans()
                 if span.name == 'seo-pipeline' and format(span.context.trace_id, '032x') == first.trace_id]
        self.assertEqual(len(roots), 2)
        self.assertEqual(self.connections, [])

    def test_the_score_and_lookup_calls_exist_with_these_argument_names(self):
        fake = FakeLangfuseClient()
        publisher = LangfuseScorePublisher(LangfuseSettings.from_environment(CONFIGURED), FixedClientFactory(fake))
        self.assertEqual(publisher.publish(RUN_ID, SCORES), 3)
        for arguments in fake.scores:                                    # what the publisher really passes
            inspect.signature(self.Langfuse.create_score).bind(self.client, **arguments)
        inspect.signature(self.Langfuse.get_trace_url).bind(self.client, trace_id='0' * 32)
        inspect.signature(self.Langfuse.auth_check).bind(self.client)
        inspect.signature(self.Langfuse.flush).bind(self.client)
        self.assertEqual(fake.create_trace_id(seed=RUN_ID), self.Langfuse.create_trace_id(seed=RUN_ID))
        self.assertEqual(self.connections, [])


if __name__ == '__main__':
    unittest.main()
