"""What makes the agent emit run-log events: the workflow-node wrapper (inside real small LangGraphs), the tool-call
instrumentor (on fake tool classes), the model-call recorder (fake LangChain callback payloads), the rejected-answer
and provider-error points, and AgentRunObservability (temp folder, fake trace sink). No model, no network."""

from abc import ABC, abstractmethod
import asyncio
from concurrent.futures import ThreadPoolExecutor
from contextlib import redirect_stdout
import inspect
import io
import json
import operator
import os
from pathlib import Path
import tempfile
from types import SimpleNamespace
from typing import Annotated, Literal, Protocol, TypedDict
import unittest
from unittest.mock import patch
import uuid

from langchain_core.language_models.fake_chat_models import GenericFakeChatModel
from langchain_core.messages import AIMessage, HumanMessage, SystemMessage
from langchain_core.runnables import RunnableConfig, RunnableLambda
from langgraph.graph import END, START, StateGraph
from langgraph.types import Command, Send

from seo_agents.agent_observability.agent_run_observability import AgentRunObservability
from seo_agents.agent_observability.tool_call_instrumentor import ToolCallInstrumentor, ToolMethodCallBudget
from seo_agents.codebase_exploration.codebase_exploration_workflow import CodebaseExplorationWorkflow
from seo_agents.codebase_exploration.llm_gap_resolution import gap_task_solver
from seo_agents.codebase_exploration.llm_gap_resolution.provider_auth_failure_latch import ProviderAuthFailureLatch
from seo_agents.codebase_exploration.site_model.site_model_workflow import SiteModelWorkflow
from seo_agents.external_service_clients.openrouter_llm.chat_model_factory import ChatModelFactory
from seo_agents.external_service_clients.openrouter_llm.model_call_event_recorder import (ModelCallEventRecorder,
                                                                                         completion_of,
                                                                                         messages_as_roles_and_contents)
from seo_agents.external_service_clients.openrouter_llm.model_call_retry import AuthError, TransportError, call_with_backoff
from seo_agents.external_service_clients.openrouter_llm.token_usage_tracking import UsageTracker
from seo_agents.external_service_clients.openrouter_llm.validated_skill_writer import ValidatedSkillWriter
from seo_agents.keyword_research.keyword_research_workflow import KeywordResearchWorkflow
from seo_agents.off_page_seo.off_page_seo_workflow import OffPageSeoWorkflow
from seo_agents.seo_optimization.seo_optimization_workflow import SeoOptimizationWorkflow
from seo_agents.shared.config.agent_tool_registry import AGENT_TOOLS, TOOL_CLASSES
from seo_agents.shared.observability.agent_run_event import (EVENT_FINISHED, EVENT_POINT, EVENT_STARTED, STATUS_ERROR,
                                                             STATUS_OK, AgentRunEvent, PointKind, SpanKind)
from seo_agents.shared.observability.agent_run_log_sinks import RUN_LOG_FILE_NAME, InMemoryLogSink
from seo_agents.shared.observability.agent_run_logger import (AgentRunLogger, get_agent_run_logger,
                                                              reset_agent_run_logger, set_agent_run_logger)
from seo_agents.shared.observability.observability_settings import ObservabilitySettings
from seo_agents.shared.observability.secret_redactor import SecretRedactor
from seo_agents.shared.observability.workflow_node_logging import (current_agent_key, logged_workflow_node,
                                                                   summarize_node_update)
from seo_agents.shared.workflow_support import step_logger


def install_logger_with_memory_sink():
    """Make an enabled logger the process-wide one; tests reset it in tearDown."""
    sink = InMemoryLogSink()
    logger = AgentRunLogger('run-1', [sink], redactor=SecretRedactor(environment={}))
    set_agent_run_logger(logger)
    return logger, sink


def events_of(sink, event_type=None, kind=None):
    return [event for event in sink.events
            if (event_type is None or event.event_type == event_type) and (kind is None or event.kind == kind)]


# ---------------------------------------------------------------------------------------------------- workflow nodes
class WorkflowState(TypedDict, total=False):
    seen: Annotated[list, operator.add]
    value: int


class NarrowInput(TypedDict, total=False):
    value: int


def plain_node(state):
    return {'seen': ['plain']}


def node_with_config(state, config):
    return {'seen': ['config:' + str(config['configurable']['customer'])]}


def node_with_typed_config(state: WorkflowState, config: RunnableConfig):
    return {'seen': ['typed']}


def node_with_narrow_input(state: NarrowInput):
    return {'seen': ['narrow:' + ','.join(sorted(state))]}


def node_with_keyword_only_injections(state, *, config, writer, store=None):
    return {'seen': ['keyword-only']}


def routing_node(state: WorkflowState) -> Command[Literal['left', 'right']]:
    return Command(goto='left', update={'seen': ['routing']})


async def async_node(state, config):
    return {'seen': ['async']}


class NodeObject:
    """A node written as a class instance, like the stage nodes of this repository."""

    name = 'node_object'

    def __call__(self, state, config: RunnableConfig):
        return {'seen': ['object:' + str(config['configurable']['customer'])]}


class NodeHolder:
    def node_method(self, state):
        return {'seen': ['method']}


def what_langgraph_sees(node):
    """How LangGraph would run `node`: input schema, Command destinations, the arguments it injects, sync or async."""
    graph = StateGraph(WorkflowState)
    graph.add_node('node', node)
    spec = graph.nodes['node']
    return {'input_schema': spec.input_schema, 'ends': spec.ends,
            'injected_arguments': sorted(spec.runnable.func_accepts), 'is_sync': spec.runnable.func is not None,
            'signature': str(inspect.signature(node))}


class LoggedWorkflowNodeTests(unittest.TestCase):
    def tearDown(self):
        reset_agent_run_logger()

    def test_langgraph_sees_the_wrapped_node_exactly_like_the_node(self):
        nodes = {'plain': plain_node, 'config': node_with_config, 'typed config': node_with_typed_config,
                 'narrow input schema': node_with_narrow_input, 'keyword-only': node_with_keyword_only_injections,
                 'command destinations': routing_node, 'async': async_node, 'object': NodeObject(),
                 'bound method': NodeHolder().node_method}
        for label, node in nodes.items():
            with self.subTest(node=label):
                self.assertEqual(what_langgraph_sees(logged_workflow_node('wf', 'node', node)), what_langgraph_sees(node))
        self.assertEqual(what_langgraph_sees(logged_workflow_node('wf', 'node', node_with_config))['injected_arguments'], ['config'])
        self.assertIs(what_langgraph_sees(logged_workflow_node('wf', 'node', node_with_narrow_input))['input_schema'], NarrowInput)
        self.assertEqual(what_langgraph_sees(logged_workflow_node('wf', 'node', routing_node))['ends'], ('left', 'right'))
        self.assertEqual(logged_workflow_node('wf', 'load', NodeObject()).__name__, 'load')

    def build_graph(self):
        """plain -> config -> object -> routing -(Command)-> left -(Send x3)-> worker -> END."""
        agent_keys = []

        def left(state):
            agent_keys.append(current_agent_key())
            return {'seen': ['left']}

        def fan_out(state):
            return [Send('worker', {'value': number}) for number in range(3)]

        def worker(item):
            agent_keys.append(current_agent_key())
            return {'seen': ['worker' + str(item['value'])]}

        graph = StateGraph(WorkflowState)
        nodes = [('plain', plain_node), ('config', node_with_config), ('object', NodeObject()), ('routing', routing_node),
                 ('left', left), ('right', plain_node), ('worker', worker)]
        for name, node in nodes:
            graph.add_node(name, logged_workflow_node('wf', name, node, agent_key='custom.left' if name == 'left' else None))
        graph.add_edge(START, 'plain')
        graph.add_edge('plain', 'config')
        graph.add_edge('config', 'object')
        graph.add_edge('object', 'routing')
        graph.add_conditional_edges('left', fan_out, ['worker'])
        graph.add_edge('worker', END)
        graph.add_edge('right', END)
        return graph.compile(), agent_keys

    def test_every_node_of_a_real_graph_becomes_a_span_and_results_are_untouched(self):
        _, sink = install_logger_with_memory_sink()
        compiled, agent_keys = self.build_graph()
        self.assertEqual([name for name in compiled.get_graph().nodes if not name.startswith('__')],
                         ['plain', 'config', 'object', 'routing', 'left', 'right', 'worker'])
        result = compiled.invoke({'seen': []}, config={'configurable': {'customer': 7}})
        self.assertEqual(result['seen'], ['plain', 'config:7', 'object:7', 'routing', 'left', 'worker0', 'worker1', 'worker2'])
        self.assertEqual(agent_keys, ['custom.left', 'wf.worker', 'wf.worker', 'wf.worker'])
        self.assertIsNone(current_agent_key())
        finished = events_of(sink, EVENT_FINISHED, SpanKind.WORKFLOW_NODE)
        self.assertEqual([event.name for event in finished[:5]], ['wf.plain', 'wf.config', 'wf.object', 'wf.routing', 'wf.left'])
        self.assertEqual([event.name for event in finished[5:]], ['wf.worker'] * 3)
        self.assertEqual({event.status for event in finished}, {STATUS_OK})
        self.assertEqual(finished[0].attributes, {'workflow': 'wf', 'node': 'plain', 'agent_key': 'wf.plain'})
        self.assertEqual(finished[4].attributes['agent_key'], 'custom.left')
        self.assertEqual(finished[0].output, {'updated_state_keys': ['seen']})
        self.assertEqual(finished[3].output, {'returned': 'Command'})
        self.assertEqual(len(events_of(sink, EVENT_STARTED, SpanKind.WORKFLOW_NODE)), 8)

    def test_without_a_configured_run_the_graph_behaves_the_same_and_logs_nothing(self):
        compiled, agent_keys = self.build_graph()
        result = compiled.invoke({'seen': []}, config={'configurable': {'customer': 7}})
        self.assertEqual(result['seen'], ['plain', 'config:7', 'object:7', 'routing', 'left', 'worker0', 'worker1', 'worker2'])
        self.assertEqual(agent_keys, [None] * 4)

    def test_a_node_that_raises_finishes_its_span_with_error_and_the_exception_is_unchanged(self):
        _, sink = install_logger_with_memory_sink()
        failure = ValueError('page has no title')

        def failing_node(state):
            raise failure

        graph = StateGraph(WorkflowState)
        graph.add_node('failing', logged_workflow_node('onpage', 'failing', failing_node))
        graph.add_edge(START, 'failing')
        graph.add_edge('failing', END)
        with self.assertRaises(ValueError) as raised:
            graph.compile().invoke({'seen': []})
        self.assertIs(raised.exception, failure)
        finished = events_of(sink, EVENT_FINISHED, SpanKind.WORKFLOW_NODE)[0]
        self.assertEqual((finished.name, finished.status, finished.error),
                         ('onpage.failing', STATUS_ERROR, 'ValueError: page has no title'))
        self.assertIsNone(current_agent_key())

    def test_spans_inside_a_node_are_children_of_the_node_span(self):
        logger, sink = install_logger_with_memory_sink()

        def node_that_calls_a_tool(state):
            with logger.span(SpanKind.TOOL_CALL, 'page_context.build') as tool_span:
                return {'value': 1, 'seen': [tool_span.parent_span_id]}

        graph = StateGraph(WorkflowState)
        graph.add_node('load', logged_workflow_node('onpage', 'load', node_that_calls_a_tool))
        graph.add_edge(START, 'load')
        graph.add_edge('load', END)
        with logger.span(SpanKind.PIPELINE_STEP, 'onpage') as step:
            result = graph.compile().invoke({'seen': []})
        node_started = events_of(sink, EVENT_STARTED, SpanKind.WORKFLOW_NODE)[0]
        self.assertEqual(result['seen'], [node_started.span_id])
        self.assertEqual(node_started.parent_span_id, step.span_id)
        self.assertEqual(node_started.stage, 'onpage')

    def test_async_node_is_logged_and_awaited(self):
        _, sink = install_logger_with_memory_sink()
        graph = StateGraph(WorkflowState)
        graph.add_node('async_node', logged_workflow_node('wf', 'async_node', async_node))
        graph.add_edge(START, 'async_node')
        graph.add_edge('async_node', END)
        result = asyncio.run(graph.compile().ainvoke({'seen': []}))
        self.assertEqual(result['seen'], ['async'])
        self.assertEqual([(event.name, event.status) for event in events_of(sink, EVENT_FINISHED)], [('wf.async_node', STATUS_OK)])

    def test_runnables_and_generator_functions_are_returned_unwrapped(self):
        def generator_node(state):
            yield {'seen': ['chunk']}

        runnable = RunnableLambda(plain_node)
        self.assertIs(logged_workflow_node('wf', 'runnable', runnable), runnable)
        self.assertIs(logged_workflow_node('wf', 'generator', generator_node), generator_node)

    def test_node_update_summary_never_contains_state_values(self):
        self.assertEqual(summarize_node_update({'contexts': {'p1': 'x' * 1000}, 'articles': []}),
                         {'updated_state_keys': ['articles', 'contexts']})
        self.assertEqual(summarize_node_update([Send('worker', {})]), {'returned': 'list', 'items': 1})
        self.assertIsNone(summarize_node_update(None))


class StageWorkflowWiringTests(unittest.TestCase):
    """Every node of the real stage graphs is wrapped, and logs an agent key that exists in AGENT_TOOLS."""

    def compiled_graphs(self):
        keyword_research = KeywordResearchWorkflow(toolkit=object(), generator=object(), judge=object())
        return {
            'codebase_exploration': CodebaseExplorationWorkflow(repo_path=tempfile.gettempdir()).build_graph(),
            'site_model': SiteModelWorkflow({}).build_graph(),
            'keyword_research': keyword_research.build_graph(),
            'keyword_research.page_loop': keyword_research.build_page_loop(),
            'onpage': SeoOptimizationWorkflow(writer=object(), research=object(), studio=object()).build_graph(),
            'offpage': OffPageSeoWorkflow(component_factory=object()).build_graph(),
        }

    def test_every_stage_node_is_logged_under_a_registered_agent_key(self):
        for workflow, compiled in self.compiled_graphs().items():
            for node_name, spec in compiled.builder.nodes.items():
                with self.subTest(workflow=workflow, node=node_name):
                    attributes = getattr(spec.runnable.func, 'workflow_node_span_attributes', None)
                    self.assertIsNotNone(attributes, 'node is not wrapped with logged_workflow_node')
                    self.assertEqual((attributes['workflow'], attributes['node']), (workflow, node_name))
                    self.assertIn(attributes['agent_key'], AGENT_TOOLS)

    def test_exploration_collectors_log_their_bare_registry_names(self):
        nodes = self.compiled_graphs()['codebase_exploration'].builder.nodes
        agent_keys = {name: spec.runnable.func.workflow_node_span_attributes['agent_key'] for name, spec in nodes.items()}
        self.assertEqual(agent_keys['routes'], 'routes')
        self.assertEqual(agent_keys['capture_snapshot'], 'codebase_exploration.repository_snapshot')
        self.assertEqual(agent_keys['build_site_model'], 'codebase_exploration.site_model')


# ---------------------------------------------------------------------------------------------------- tool calls
class SkillWriterBase:
    """Stands for a shared base class of the code base (ValidatedSkillWriter for ContentWriter)."""

    def write(self, skill, packet):
        return {'skill': skill, 'model': self.model('small')}

    def model(self, tier):
        return 'model-for-' + tier

    def name(self):
        return 'hidden by the property of the subclass'


class FakeWriterTool(SkillWriterBase):
    label = 'a class constant'

    class Settings:
        def nested_class_method(self):
            return 'nested'

    def __init__(self, prefix='answer'):
        self.prefix = prefix

    @property
    def name(self):
        return 'fake-writer'

    def describe(self, page, *extra, detail='short'):
        return self.prefix + ':' + page + ':' + detail + ':' + str(len(extra))

    def fail(self, reason):
        raise KeyError(reason)

    def stream(self, count):
        yield from range(count)

    async def fetch_later(self):
        return 'later'

    def _private_helper(self):
        return 'private'

    def describe_twice(self, page):
        return [self.describe(page), self.describe(page, detail='long')]

    def __call__(self, value):
        return value * 2

    @staticmethod
    def normalize(text):
        return text.strip().lower()

    @classmethod
    def from_prefix(cls, prefix):
        return cls(prefix)


class AbstractTool(ABC):
    @abstractmethod
    def run(self, value):
        """Implemented by subclasses."""

    def helper(self, value):
        return value + 1


class ToolProtocol(Protocol):
    def ask(self, question): ...


FAKE_TOOL_CLASSES = {'fake_writer': FakeWriterTool, 'abstract_tool': AbstractTool, 'tool_protocol': ToolProtocol}


def load_fake_tool_class(tool_name):
    if tool_name == 'missing_tool':
        raise ImportError('no module named missing_tool')
    return FAKE_TOOL_CLASSES[tool_name]


def class_attributes():
    return {name: dict(vars(cls)) for name, cls in FAKE_TOOL_CLASSES.items()}


class ToolCallInstrumentorTests(unittest.TestCase):
    def setUp(self):
        self.attributes_before = class_attributes()
        self.instrumentor = ToolCallInstrumentor(tool_names=tuple(FAKE_TOOL_CLASSES), load_tool_class=load_fake_tool_class,
                                                 call_limit=3)
        self.logger, self.sink = install_logger_with_memory_sink()
        self.instrumentor.install()

    def tearDown(self):
        self.instrumentor.uninstall()
        reset_agent_run_logger()

    def assert_classes_restored(self):
        after = class_attributes()
        for name, before in self.attributes_before.items():
            self.assertEqual(list(after[name]), list(before), name)
            for attribute, value in before.items():
                self.assertIs(after[name][attribute], value, name + '.' + attribute)

    def tool_spans(self, event_type=EVENT_FINISHED):
        return events_of(self.sink, event_type, SpanKind.TOOL_CALL)

    def test_instance_method_call_is_logged_with_named_arguments_and_result(self):
        self.assertEqual(FakeWriterTool().describe('/pricing', 'x', 'y', detail='long'), 'answer:/pricing:long:2')
        started, finished = self.tool_spans(EVENT_STARTED)[0], self.tool_spans()[0]
        self.assertEqual(started.name, 'fake_writer.describe')
        self.assertEqual(started.input, {'page': '/pricing', 'arg1': 'x', 'arg2': 'y', 'detail': 'long'})
        self.assertEqual(started.attributes, {'tool': 'fake_writer', 'method': 'describe', 'tool_class': 'FakeWriterTool'})
        self.assertEqual((finished.status, finished.output), (STATUS_OK, 'answer:/pricing:long:2'))

    def test_static_class_and_call_methods_keep_working_and_are_logged(self):
        self.assertEqual(FakeWriterTool.normalize('  Hello '), 'hello')
        self.assertEqual(FakeWriterTool().normalize(' A '), 'a')
        built = FakeWriterTool.from_prefix('p')
        self.assertIsInstance(built, FakeWriterTool)
        self.assertEqual(built.prefix, 'p')
        self.assertEqual(built(21), 42)
        self.assertIsInstance(vars(FakeWriterTool)['normalize'], staticmethod)
        self.assertIsInstance(vars(FakeWriterTool)['from_prefix'], classmethod)
        started = self.tool_spans(EVENT_STARTED)
        self.assertEqual([(event.name, event.input) for event in started],
                         [('fake_writer.normalize', {'text': '  Hello '}), ('fake_writer.normalize', {'text': ' A '}),
                          ('fake_writer.from_prefix', {'prefix': 'p'}), ('fake_writer.__call__', {'value': 21})])
        self.assertEqual(self.tool_spans()[2].output, '<FakeWriterTool>')

    def test_inherited_public_methods_are_logged_under_the_tool_and_the_base_class_is_untouched(self):
        base_write = vars(SkillWriterBase)['write']
        self.assertEqual(FakeWriterTool().write('page-plan', {'url': '/'}), {'skill': 'page-plan', 'model': 'model-for-small'})
        self.assertIs(vars(SkillWriterBase)['write'], base_write)
        self.assertEqual(SkillWriterBase().write('s', {}), {'skill': 's', 'model': 'model-for-small'})   # the base class is not a tool
        started = self.tool_spans(EVENT_STARTED)
        self.assertEqual([event.name for event in started], ['fake_writer.write', 'fake_writer.model'])
        self.assertEqual(started[1].parent_span_id, started[0].span_id)   # write() called model(): a child span
        self.assertEqual(started[0].input, {'skill': 'page-plan', 'packet': {'url': '/'}})

    def test_properties_private_methods_generators_async_and_nested_classes_are_not_wrapped(self):
        tool = FakeWriterTool()
        self.assertEqual(tool.name, 'fake-writer')
        self.assertEqual(tool._private_helper(), 'private')
        self.assertEqual(list(tool.stream(3)), [0, 1, 2])
        self.assertEqual(asyncio.run(tool.fetch_later()), 'later')
        self.assertEqual(FakeWriterTool.Settings().nested_class_method(), 'nested')
        self.assertEqual(FakeWriterTool.label, 'a class constant')
        self.assertEqual(self.sink.events, [])
        wrapped = {method.method_name for method in self.instrumentor.instrumented_methods if method.tool_name == 'fake_writer'}
        self.assertEqual(wrapped, {'describe', 'fail', 'describe_twice', '__call__', 'normalize', 'from_prefix', 'write', 'model'})

    def test_abstract_methods_and_protocols_are_skipped(self):
        wrapped = {(method.tool_name, method.method_name) for method in self.instrumentor.instrumented_methods}
        self.assertIn(('abstract_tool', 'helper'), wrapped)
        self.assertNotIn(('abstract_tool', 'run'), wrapped)
        self.assertFalse([name for tool, name in wrapped if tool == 'tool_protocol'])

    def test_wrappers_keep_name_docstring_and_signature(self):
        self.assertEqual(FakeWriterTool.describe.__name__, 'describe')
        self.assertEqual(FakeWriterTool.describe.__qualname__, 'FakeWriterTool.describe')
        self.assertEqual(str(inspect.signature(FakeWriterTool.describe)), "(self, page, *extra, detail='short')")
        self.assertEqual(str(inspect.signature(FakeWriterTool().describe)), "(page, *extra, detail='short')")
        self.assertEqual(AbstractTool.__abstractmethods__, frozenset({'run'}))

    def test_exception_propagates_unchanged_and_the_span_records_the_error(self):
        with self.assertRaises(KeyError) as raised:
            FakeWriterTool().fail('missing page')
        self.assertEqual(raised.exception.args, ('missing page',))
        finished = self.tool_spans()[0]
        self.assertEqual((finished.name, finished.status), ('fake_writer.fail', STATUS_ERROR))
        self.assertIn('KeyError', finished.error)

    def test_nested_tool_calls_are_children(self):
        FakeWriterTool().describe_twice('/a')
        started = self.tool_spans(EVENT_STARTED)
        self.assertEqual([event.name for event in started],
                         ['fake_writer.describe_twice', 'fake_writer.describe', 'fake_writer.describe'])
        self.assertEqual({event.parent_span_id for event in started[1:]}, {started[0].span_id})

    def test_tool_call_inside_a_workflow_node_records_the_agent_key(self):
        node = logged_workflow_node('onpage', 'page_plan', lambda state: {'value': len(FakeWriterTool().describe('/a'))})
        node({})
        started = self.tool_spans(EVENT_STARTED)[0]
        node_started = events_of(self.sink, EVENT_STARTED, SpanKind.WORKFLOW_NODE)[0]
        self.assertEqual(started.attributes['agent_key'], 'onpage.page_plan')
        self.assertEqual(started.parent_span_id, node_started.span_id)

    def test_flood_control_logs_the_first_calls_and_counts_the_rest(self):
        tool = FakeWriterTool()
        results = [tool.describe('/page-' + str(number)) for number in range(10)]
        tool.normalize('once')
        self.assertEqual(len(results), 10)
        self.assertEqual(results[9], 'answer:/page-9:short:0')
        self.assertEqual(len([event for event in self.tool_spans() if event.name == 'fake_writer.describe']), 3)
        self.instrumentor.uninstall()
        suppressed = events_of(self.sink, EVENT_POINT, PointKind.TOOL_CALLS_SUPPRESSED)
        self.assertEqual([(event.name, event.attributes) for event in suppressed],
                         [('fake_writer.describe', {'tool': 'fake_writer', 'method': 'describe', 'suppressed_calls': 7})])
        self.assertIn('7 more calls', suppressed[0].message)

    def test_a_new_install_starts_a_new_count(self):
        tool = FakeWriterTool()
        for _ in range(5):
            tool.describe('/a')
        self.instrumentor.uninstall()
        self.instrumentor.install()
        tool.describe('/a')
        self.assertEqual(len([event for event in self.tool_spans() if event.name == 'fake_writer.describe']), 4)

    def test_call_counter_is_thread_safe(self):
        budget = ToolMethodCallBudget(call_limit=10)
        with ThreadPoolExecutor(max_workers=8) as pool:
            detailed = list(pool.map(lambda _: budget.take_detailed_call(), range(2000)))
        self.assertEqual(sum(detailed), 10)
        self.assertEqual(budget.suppressed_calls(), 1990)
        tool = FakeWriterTool()
        with ThreadPoolExecutor(max_workers=8) as pool:
            list(pool.map(lambda number: tool.describe('/p' + str(number)), range(200)))
        self.assertEqual(len(self.tool_spans()), 3)

    def test_uninstall_restores_every_attribute_exactly_and_can_be_repeated(self):
        self.assertIsNot(vars(FakeWriterTool)['describe'], self.attributes_before['fake_writer']['describe'])
        self.assertIn('write', vars(FakeWriterTool))
        for _ in range(3):
            self.instrumentor.uninstall()
            self.assert_classes_restored()
            self.assertNotIn('write', vars(FakeWriterTool))
            self.instrumentor.install()
        self.instrumentor.uninstall()
        self.instrumentor.uninstall()   # a second uninstall is harmless
        self.assert_classes_restored()
        FakeWriterTool().describe('/after')
        self.assertEqual(self.sink.events, [])

    def test_double_install_does_not_wrap_twice(self):
        wrapped_once = vars(FakeWriterTool)['describe']
        count = len(self.instrumentor.instrumented_methods)
        self.instrumentor.install()
        self.assertIs(vars(FakeWriterTool)['describe'], wrapped_once)
        self.assertEqual(len(self.instrumentor.instrumented_methods), count)
        FakeWriterTool().describe('/a')
        self.assertEqual(len(self.tool_spans()), 1)

    def test_disabled_logger_calls_straight_through_and_does_not_count(self):
        reset_agent_run_logger()
        tool = FakeWriterTool()
        self.assertEqual([tool.describe('/a') for _ in range(10)][0], 'answer:/a:short:0')
        self.assertEqual(self.sink.events, [])
        set_agent_run_logger(self.logger)
        self.instrumentor.uninstall()
        self.assertEqual(events_of(self.sink, EVENT_POINT), [])

    def test_a_tool_class_that_cannot_be_imported_is_skipped_and_reported_once(self):
        self.instrumentor.uninstall()
        instrumentor = ToolCallInstrumentor(tool_names=('missing_tool', 'abstract_tool'), load_tool_class=load_fake_tool_class)
        terminal = io.StringIO()
        with redirect_stdout(terminal):
            instrumentor.install()
            instrumentor.uninstall()
            instrumentor.install()
        try:
            self.assertEqual(terminal.getvalue().count('tool calls of missing_tool are not logged: ImportError'), 1)
            self.assertEqual([method.tool_name for method in instrumentor.instrumented_methods], ['abstract_tool'])
        finally:
            instrumentor.uninstall()

    def test_a_second_instrumentor_does_not_wrap_an_already_wrapped_method(self):
        second = ToolCallInstrumentor(tool_names=('fake_writer',), load_tool_class=load_fake_tool_class)
        second.install()
        try:
            self.assertEqual(second.instrumented_methods, [])
            FakeWriterTool().describe('/a')
            self.assertEqual(len(self.tool_spans()), 1)
        finally:
            second.uninstall()

    def test_an_argument_that_cannot_be_summarized_does_not_break_the_call(self):
        class PacketChangedByAnotherThread(dict):
            def items(self):
                raise RuntimeError('dictionary changed size during iteration')

        result = FakeWriterTool().write('page-plan', PacketChangedByAnotherThread(url='/'))
        self.assertEqual(result, {'skill': 'page-plan', 'model': 'model-for-small'})
        started, finished = self.tool_spans(EVENT_STARTED)[0], self.tool_spans()[-1]
        self.assertEqual(started.input, '<could not be summarized>')
        self.assertEqual((finished.name, finished.status), ('fake_writer.write', STATUS_OK))

    def test_default_instrumentor_covers_the_registered_tools(self):
        self.assertEqual(ToolCallInstrumentor().tool_names, tuple(TOOL_CLASSES))


# ---------------------------------------------------------------------------------------------------- model calls
def chat_message(role, content):
    return SimpleNamespace(type=role, content=content)


def model_response(text, *, input_tokens=100, output_tokens=20, cache_read=40, finish_reason='stop', tool_calls=None):
    message = SimpleNamespace(content=text, tool_calls=tool_calls or [],
                              usage_metadata={'input_tokens': input_tokens, 'output_tokens': output_tokens,
                                              'input_token_details': {'cache_read': cache_read}},
                              response_metadata={'finish_reason': finish_reason})
    return SimpleNamespace(generations=[[SimpleNamespace(message=message)]])


class ModelCallEventRecorderTests(unittest.TestCase):
    def setUp(self):
        self.logger, self.sink = install_logger_with_memory_sink()
        self.messages = [[chat_message('system', [{'type': 'text', 'text': 'You write titles.', 'cache_control': {}}]),
                          chat_message('human', '{"url": "/pricing"}')]]

    def tearDown(self):
        reset_agent_run_logger()

    def test_start_and_end_become_one_model_call_span_with_messages_completion_tokens_and_cost(self):
        recorder = ModelCallEventRecorder('provider/model-a', 'mid', 'onpage:page-plan', log_prompts=True)
        run_id = uuid.uuid4()
        with patch.dict(os.environ, {'SEO_MODEL_PRICES': json.dumps({'provider/model-a': [1.0, 2.0, 0.5]})}):
            with self.logger.span(SpanKind.TOOL_CALL, 'content_writer.ask') as tool_span:
                recorder.on_chat_model_start({}, self.messages, run_id=run_id)
                recorder.on_llm_end(model_response('{"title": "Pricing"}'), run_id=run_id)
        started, finished = events_of(self.sink, kind=SpanKind.MODEL_CALL)
        self.assertEqual((started.name, started.parent_span_id), ('onpage:page-plan', tool_span.span_id))
        self.assertEqual(started.input, [{'role': 'system', 'content': 'You write titles.'},
                                         {'role': 'human', 'content': '{"url": "/pricing"}'}])
        self.assertEqual(started.attributes, {'model': 'provider/model-a', 'tier': 'mid', 'label': 'onpage:page-plan'})
        self.assertEqual((finished.status, finished.output), (STATUS_OK, '{"title": "Pricing"}'))
        # 60 plain + 40 cached input tokens at half price + 20 output tokens, per million
        self.assertEqual(finished.attributes, {'model': 'provider/model-a', 'tier': 'mid', 'label': 'onpage:page-plan',
                                               'input_tokens': 100, 'output_tokens': 20, 'cached_input_tokens': 40,
                                               'cost_usd': 0.00012, 'finish_reason': 'stop'})
        self.assertEqual(recorder.open_calls, {})

    def test_span_is_named_after_the_model_when_there_is_no_label_and_unknown_price_is_left_out(self):
        recorder = ModelCallEventRecorder('provider/unpriced-model', 'small', None, log_prompts=True)
        run_id = uuid.uuid4()
        with patch.dict(os.environ, {'SEO_MODEL_PRICES': '{}'}):
            recorder.on_chat_model_start({}, self.messages, run_id=run_id)
            recorder.on_llm_end(model_response('ok', finish_reason=None), run_id=run_id)
        finished = events_of(self.sink, EVENT_FINISHED)[0]
        self.assertEqual(finished.name, 'provider/unpriced-model')
        self.assertNotIn('cost_usd', finished.attributes)
        self.assertNotIn('finish_reason', finished.attributes)

    def test_error_finishes_the_span_with_status_error(self):
        recorder = ModelCallEventRecorder('provider/model-a', 'small', 'keyword:generate', log_prompts=True)
        run_id = uuid.uuid4()
        recorder.on_chat_model_start({}, self.messages, run_id=run_id)
        recorder.on_llm_error(TimeoutError('request timed out'), run_id=run_id)
        finished = events_of(self.sink, EVENT_FINISHED)[0]
        self.assertEqual((finished.status, finished.error), (STATUS_ERROR, 'TimeoutError: request timed out'))
        recorder.on_llm_error(TimeoutError('late duplicate'), run_id=run_id)   # nothing open any more: ignored
        self.assertEqual(len(events_of(self.sink, EVENT_FINISHED)), 1)

    def test_prompts_and_completions_stay_out_of_the_log_when_switched_off(self):
        recorder = ModelCallEventRecorder('provider/model-a', 'small', 'keyword:generate', log_prompts=False)
        run_id = uuid.uuid4()
        recorder.on_chat_model_start({}, self.messages, run_id=run_id)
        recorder.on_llm_end(model_response('secret completion'), run_id=run_id)
        started, finished = events_of(self.sink, kind=SpanKind.MODEL_CALL)
        self.assertIsNone(started.input)
        self.assertIsNone(finished.output)
        self.assertEqual(finished.attributes['output_tokens'], 20)

    def test_prompt_logging_default_comes_from_the_environment(self):
        with patch.dict(os.environ, {'SEO_RUN_LOG_PROMPTS': '0'}):
            self.assertFalse(ModelCallEventRecorder('m', 'small', None).log_prompts)
        with patch.dict(os.environ, {'SEO_RUN_LOG_PROMPTS': '1'}):
            self.assertTrue(ModelCallEventRecorder('m', 'small', None).log_prompts)

    def test_concurrent_calls_are_kept_apart_by_run_id(self):
        recorder = ModelCallEventRecorder('provider/model-a', 'small', 'gap', log_prompts=True)
        first, second = uuid.uuid4(), uuid.uuid4()
        recorder.on_chat_model_start({}, self.messages, run_id=first)
        recorder.on_chat_model_start({}, self.messages, run_id=second)
        recorder.on_llm_end(model_response('second answer'), run_id=second)
        recorder.on_llm_end(model_response('first answer'), run_id=first)
        started = events_of(self.sink, EVENT_STARTED)
        finished = events_of(self.sink, EVENT_FINISHED)
        self.assertEqual([(event.span_id, event.output) for event in finished],
                         [(started[1].span_id, 'second answer'), (started[0].span_id, 'first answer')])

    def test_disabled_logger_records_nothing(self):
        reset_agent_run_logger()
        recorder = ModelCallEventRecorder('provider/model-a', 'small', 'gap', log_prompts=True)
        run_id = uuid.uuid4()
        recorder.on_chat_model_start({}, self.messages, run_id=run_id)
        recorder.on_llm_end(model_response('answer'), run_id=run_id)
        self.assertEqual((self.sink.events, recorder.open_calls), ([], {}))

    def test_recorder_works_as_a_callback_of_a_real_langchain_chat_model(self):
        recorder = ModelCallEventRecorder('provider/model-a', 'small', 'onpage:search-intent', log_prompts=True)
        answer = AIMessage(content='{"intent": "informational"}', response_metadata={'finish_reason': 'stop'},
                           usage_metadata={'input_tokens': 10, 'output_tokens': 3, 'total_tokens': 13})
        model = GenericFakeChatModel(messages=iter([answer]), callbacks=[recorder])
        with self.logger.span(SpanKind.TOOL_CALL, 'content_writer.ask') as tool_span:
            reply = model.invoke([SystemMessage(content=[{'type': 'text', 'text': 'Classify the intent.'}]),
                                  HumanMessage(content='{"url": "/"}')])
        self.assertEqual(reply.content, '{"intent": "informational"}')
        started, finished = events_of(self.sink, kind=SpanKind.MODEL_CALL)
        self.assertEqual(started.parent_span_id, tool_span.span_id)
        self.assertEqual(started.input, [{'role': 'system', 'content': 'Classify the intent.'},
                                         {'role': 'human', 'content': '{"url": "/"}'}])
        self.assertEqual((finished.status, finished.output), (STATUS_OK, '{"intent": "informational"}'))
        self.assertEqual((finished.attributes['input_tokens'], finished.attributes['output_tokens'],
                          finished.attributes['finish_reason']), (10, 3, 'stop'))

    def test_message_and_completion_helpers(self):
        self.assertEqual(messages_as_roles_and_contents([[chat_message('ai', 'hello')], [chat_message('tool', 'result')]]),
                         [{'role': 'ai', 'content': 'hello'}, {'role': 'tool', 'content': 'result'}])
        self.assertEqual(completion_of(SimpleNamespace(content='plain', tool_calls=[])), 'plain')
        with_tools = SimpleNamespace(content='', tool_calls=[{'name': 'read', 'args': {'path': 'a.py'}, 'id': 'call-1'}])
        self.assertEqual(completion_of(with_tools), {'text': '', 'tool_calls': [{'name': 'read', 'args': {'path': 'a.py'}}]})

    def test_chat_model_factory_attaches_the_usage_tracker_and_the_recorder(self):
        with patch.dict(os.environ, {'OPENROUTER_API_KEY': 'k'}, clear=True), patch('langchain_openai.ChatOpenAI') as constructor:
            ChatModelFactory().create('mid', label='onpage:page-plan')
            usage_tracker, recorder = constructor.call_args.kwargs['callbacks']
            self.assertIsInstance(usage_tracker, UsageTracker)
            self.assertIsInstance(recorder, ModelCallEventRecorder)
            self.assertEqual((recorder.model, recorder.tier, recorder.label),
                             (constructor.call_args.kwargs['model'], 'mid', 'onpage:page-plan'))
            ChatModelFactory(usage_tracker_factory=lambda model, tier, label: 'tracker',
                             model_call_event_recorder_factory=lambda model, tier, label: ('recorder', tier)).create('small')
            self.assertEqual(constructor.call_args.kwargs['callbacks'], ['tracker', ('recorder', 'small')])


# ---------------------------------------------------------------------------------------------------- point events
class ScriptedModel:
    """A chat model fake that replays its answers (text, or an exception to raise) in order."""

    def __init__(self, answers):
        self.answers = list(answers)

    def invoke(self, messages):
        answer = self.answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return SimpleNamespace(content=answer)


class TitleWriter(ValidatedSkillWriter):
    label_prefix = 'onpage'
    attempts_env = 'SEO_TEST_TITLE_WRITER_ATTEMPTS'

    def load_skill(self, name):
        return 'Write a title as JSON.', {}

    def skill_ladder(self, name):
        return ['small', 'small', 'mid']

    def failure(self, skill, errors):
        return RuntimeError(skill + ' failed: ' + '; '.join(errors))


def require_title(answer):
    if 'title' not in answer:
        raise ValueError('title is missing')
    return answer


def gap_attribution_task():
    candidates = [{'id': 'c1', 'kind': 'literal', 'file': 'src/App.jsx', 'line': 280},
                  {'id': 'c2', 'kind': 'json', 'file': 'nav.json', 'line': 3, 'pointer': '/1/label'}]
    return {'task': 'attribute_value', 'page_id': 'p1', 'field': '/links/out/0',
            'packet': {'field': '/links/out/0', 'observed': 'About', 'candidates': candidates}, '_candidates': candidates}


class PointEventTests(unittest.TestCase):
    def setUp(self):
        self.logger, self.sink = install_logger_with_memory_sink()
        self.terminal = io.StringIO()

    def tearDown(self):
        reset_agent_run_logger()

    def points(self, kind):
        return events_of(self.sink, EVENT_POINT, kind)

    def test_validated_skill_writer_logs_each_rejected_attempt(self):
        model = ScriptedModel(['not json at all', '{"heading": "x"}', '{"title": "Pricing"}'])
        writer = TitleWriter(lambda tier, label: model, attempts=3)
        with redirect_stdout(self.terminal):
            answer, meta = writer.write('page-plan', {'url': '/pricing'}, require_title)
        self.assertEqual((answer, meta['attempts'], meta['tier']), ({'title': 'Pricing'}, 3, 'mid'))
        rejected = self.points(PointKind.VALIDATION_REJECTED)
        self.assertEqual([event.name for event in rejected], ['onpage:page-plan'] * 2)
        self.assertEqual(rejected[0].attributes, {'writer': 'onpage', 'skill': 'page-plan', 'attempt': 1, 'tier': 'small',
                                                  'feedback': 'ValueError: answer is not a JSON object'})
        self.assertEqual((rejected[1].attributes['attempt'], rejected[1].message), (2, 'ValueError: title is missing'))

    def test_validated_skill_writer_is_unchanged_without_a_configured_run(self):
        reset_agent_run_logger()
        writer = TitleWriter(lambda tier, label: ScriptedModel(['{}', '{}']), attempts=2)
        with redirect_stdout(self.terminal), self.assertRaises(RuntimeError) as raised:
            writer.write('page-plan', {}, require_title)
        self.assertIn('page-plan failed: ValueError: title is missing', str(raised.exception))
        self.assertEqual(self.sink.events, [])

    def test_gap_worker_logs_each_rejected_answer(self):
        answers = ['{"candidate": "c9", "reason": ""}', '{"candidate": "c9", "reason": ""}', '{"candidate": "c1", "reason": "ok"}']
        model = ScriptedModel(answers)
        with redirect_stdout(self.terminal):
            result = gap_task_solver.solve_uncached(gap_attribution_task(), None,
                                                    model_factory=lambda tier, temperature=0, label=None: model,
                                                    auth_failure_latch=ProviderAuthFailureLatch())
        self.assertEqual((result['status'], result['attempts']), ('resolved', 3))
        rejected = self.points(PointKind.VALIDATION_REJECTED)
        self.assertEqual([(event.name, event.attributes['attempt'], event.attributes['tier']) for event in rejected],
                         [('gap_worker:attribute-value', 1, 'small'), ('gap_worker:attribute-value', 2, 'small')])
        self.assertEqual(rejected[0].attributes['writer'], 'gap_worker')
        self.assertEqual(rejected[0].attributes['feedback'], result['errors'][0])

    def test_transport_failures_are_logged_per_attempt_and_retried(self):
        outcomes = [TimeoutError('timed out'), ConnectionError('connection reset'), 'answer']

        def flaky():
            outcome = outcomes.pop(0)
            if isinstance(outcome, Exception):
                raise outcome
            return outcome

        self.assertEqual(call_with_backoff(flaky, sleep=lambda seconds: None, label='attribute_value'), 'answer')
        errors = self.points(PointKind.PROVIDER_ERROR)
        self.assertEqual([(event.name, event.attributes) for event in errors],
                         [('attribute_value', {'error_kind': 'transport', 'attempt': 1}),
                          ('attribute_value', {'error_kind': 'transport', 'attempt': 2})])
        self.assertEqual(errors[0].message, 'TimeoutError: timed out')

    def test_auth_failure_is_logged_once_and_not_retried(self):
        def denied():
            raise RuntimeError('401 Unauthorized: invalid api key')

        with self.assertRaises(AuthError):
            call_with_backoff(denied, sleep=lambda seconds: None)
        errors = self.points(PointKind.PROVIDER_ERROR)
        self.assertEqual([(event.name, event.attributes) for event in errors],
                         [('openrouter', {'error_kind': 'auth', 'attempt': 1})])

    def test_last_transport_failure_and_non_provider_errors(self):
        def always_down():
            raise TimeoutError('timed out')

        with self.assertRaises(TransportError):
            call_with_backoff(always_down, attempts=2, sleep=lambda seconds: None)
        self.assertEqual(len(self.points(PointKind.PROVIDER_ERROR)), 2)

        def invalid_answer():
            raise ValueError('answer is not a JSON object')

        with self.assertRaises(ValueError):
            call_with_backoff(invalid_answer, sleep=lambda seconds: None)
        self.assertEqual(len(self.points(PointKind.PROVIDER_ERROR)), 2)   # an invalid answer is not a provider failure


# ---------------------------------------------------------------------------------------------------- one run
class RecordingInstrumentor:
    def __init__(self, fail_on_install=False):
        self.calls = []
        self.fail_on_install = fail_on_install

    def install(self):
        self.calls.append('install')
        if self.fail_on_install:
            raise RuntimeError('cannot patch tools')

    def uninstall(self):
        self.calls.append('uninstall')


class FakeTraceSink(InMemoryLogSink):
    closed = False

    def close(self):
        self.closed = True


class FakeTraceSinkFactory:
    def __init__(self, sink=None, error=None):
        self.sink, self.error = sink, error
        self.created_with = []

    def create(self, run_id, run_name, attributes=None):
        self.created_with.append((run_id, run_name, attributes))
        if self.error is not None:
            raise self.error
        return self.sink


class AgentRunObservabilityTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.terminal = io.StringIO()

    def tearDown(self):
        reset_agent_run_logger()

    def settings(self, **overrides):
        values = {'enabled': True, 'run_id': 'run-42', 'run_log_root': Path(self.directory.name), 'console': False,
                  'log_prompts': True, 'payload_chars': 50, 'tool_call_limit': 2}
        return ObservabilitySettings(**{**values, **overrides})

    def observability(self, trace_sink_factory=None, instrumentor=None, **setting_overrides):
        return AgentRunObservability(self.settings(**setting_overrides),
                                     trace_sink_factory=trace_sink_factory or FakeTraceSinkFactory(),
                                     tool_call_instrumentor=instrumentor or RecordingInstrumentor())

    def logged_events(self):
        path = Path(self.directory.name) / 'run-42' / RUN_LOG_FILE_NAME
        return [AgentRunEvent.from_json_dict(json.loads(line)) for line in path.read_text(encoding='utf-8').splitlines()]

    def test_start_and_finish_write_the_run_log_and_restore_the_process(self):
        trace_sink = FakeTraceSink()
        factory, instrumentor = FakeTraceSinkFactory(trace_sink), RecordingInstrumentor()
        observability = self.observability(factory, instrumentor)
        listeners_before = list(step_logger.LOG_LISTENERS)
        with redirect_stdout(self.terminal):
            logger = observability.start('seo-pipeline', phase='analyze', attributes={'github_url': 'https://github.com/o/r'})
            self.assertIs(get_agent_run_logger(), logger)
            self.assertTrue(logger.enabled)
            self.assertEqual((logger.run_id, logger.run_dir), ('run-42', Path(self.directory.name) / 'run-42'))
            self.assertEqual(logger.summarizer.max_text_chars, 50)
            step_logger.log('cloning')
            with logger.span(SpanKind.PIPELINE_STEP, 'clone'):
                pass
            observability.finish()
        self.assertFalse(get_agent_run_logger().enabled)
        self.assertEqual(step_logger.LOG_LISTENERS, listeners_before)
        self.assertEqual(instrumentor.calls, ['install', 'uninstall'])
        self.assertEqual(factory.created_with, [('run-42', 'seo-pipeline', {'github_url': 'https://github.com/o/r'})])
        self.assertTrue(trace_sink.closed)
        events = self.logged_events()
        self.assertEqual(events, [AgentRunEvent.from_json_dict(event.to_json_dict()) for event in trace_sink.events])
        self.assertEqual((events[0].event_type, events[0].kind, events[0].name), (EVENT_STARTED, SpanKind.RUN, 'seo-pipeline'))
        self.assertEqual(events[0].attributes, {'phase': 'analyze', 'github_url': 'https://github.com/o/r'})
        self.assertEqual((events[1].kind, events[1].message, events[1].parent_span_id), (PointKind.MESSAGE, 'cloning', events[0].span_id))
        self.assertEqual(events[2].parent_span_id, events[0].span_id)
        self.assertEqual((events[-1].event_type, events[-1].kind, events[-1].status), (EVENT_FINISHED, SpanKind.RUN, STATUS_OK))
        self.assertIn('agent run log written to ' + str(Path(self.directory.name) / 'run-42') + ' (run id run-42)',
                      self.terminal.getvalue())
        self.assertEqual((observability.run_id, observability.run_dir), ('run-42', Path(self.directory.name) / 'run-42'))

    def test_finish_with_an_error_marks_the_run_span(self):
        observability = self.observability()
        with redirect_stdout(self.terminal):
            observability.start('seo-pipeline', phase='all')
            observability.finish(error=RuntimeError('clone failed'))
        finished = self.logged_events()[-1]
        self.assertEqual((finished.status, finished.error), (STATUS_ERROR, 'RuntimeError: clone failed'))

    def test_observed_run_finishes_and_reraises(self):
        observability = self.observability()
        with redirect_stdout(self.terminal), self.assertRaises(KeyError):
            with observability.observed_run('keyword_research cli', phase='cli') as logger:
                self.assertTrue(logger.enabled)
                raise KeyError('reports')
        self.assertFalse(get_agent_run_logger().enabled)
        finished = self.logged_events()[-1]
        self.assertEqual((finished.kind, finished.status), (SpanKind.RUN, STATUS_ERROR))
        self.assertIn('KeyError', finished.error)

    def test_observed_run_treats_a_clean_exit_as_success(self):
        observability = self.observability()
        with redirect_stdout(self.terminal), self.assertRaises(SystemExit):
            with observability.observed_run('onpage cli', phase='cli'):
                raise SystemExit(0)
        self.assertEqual(self.logged_events()[-1].status, STATUS_OK)

    def test_the_real_instrumentor_logs_tool_calls_and_reports_suppressed_ones_inside_the_run(self):
        instrumentor = ToolCallInstrumentor(tool_names=('fake_writer',), load_tool_class=load_fake_tool_class, call_limit=2)
        observability = self.observability(instrumentor=instrumentor)
        with redirect_stdout(self.terminal):
            with observability.observed_run('seo-pipeline', phase='all'):
                for _ in range(5):
                    FakeWriterTool().model('small')
        self.assertNotIn('model', vars(FakeWriterTool))
        events = self.logged_events()
        run_span_id = events[0].span_id
        tool_spans = [event for event in events if event.kind == SpanKind.TOOL_CALL and event.event_type == EVENT_FINISHED]
        suppressed = [event for event in events if event.kind == PointKind.TOOL_CALLS_SUPPRESSED]
        self.assertEqual(len(tool_spans), 2)
        self.assertEqual({event.parent_span_id for event in tool_spans}, {run_span_id})
        self.assertEqual([(event.attributes['suppressed_calls'], event.parent_span_id) for event in suppressed], [(3, run_span_id)])
        self.assertEqual((events[-1].kind, events[-1].event_type), (SpanKind.RUN, EVENT_FINISHED))

    def test_disabled_settings_start_nothing(self):
        factory, instrumentor = FakeTraceSinkFactory(FakeTraceSink()), RecordingInstrumentor()
        observability = self.observability(factory, instrumentor, enabled=False)
        with redirect_stdout(self.terminal):
            logger = observability.start('seo-pipeline', phase='analyze')
            observability.finish()
        self.assertFalse(logger.enabled)
        self.assertEqual((instrumentor.calls, factory.created_with, self.terminal.getvalue()), ([], [], ''))
        self.assertEqual(list(Path(self.directory.name).iterdir()), [])
        self.assertIsNone(observability.run_dir)
        self.assertEqual(observability.run_id, 'run-42')

    def test_finish_without_start_does_nothing(self):
        instrumentor = RecordingInstrumentor()
        with redirect_stdout(self.terminal):
            self.observability(instrumentor=instrumentor).finish()
        self.assertEqual((instrumentor.calls, self.terminal.getvalue()), ([], ''))

    def test_second_start_returns_the_active_logger_and_does_not_stack(self):
        instrumentor = RecordingInstrumentor()
        observability = self.observability(instrumentor=instrumentor)
        with redirect_stdout(self.terminal):
            first = observability.start('seo-pipeline', phase='analyze')
            second = observability.start('seo-pipeline', phase='analyze')
            self.assertIs(first, second)
            self.assertEqual(instrumentor.calls, ['install'])
            observability.finish()
            observability.finish()
        self.assertEqual(instrumentor.calls, ['install', 'uninstall'])
        run_events = [event for event in self.logged_events() if event.kind == SpanKind.RUN]
        self.assertEqual([event.event_type for event in run_events], [EVENT_STARTED, EVENT_FINISHED])

    def test_a_second_object_joins_the_run_in_progress_and_does_not_end_it(self):
        outer = self.observability()
        inner_instrumentor = RecordingInstrumentor()
        inner = self.observability(instrumentor=inner_instrumentor, run_id='run-43')
        with redirect_stdout(self.terminal):
            outer_logger = outer.start('seo-pipeline', phase='all')
            self.assertIs(inner.start('onpage cli', phase='cli'), outer_logger)
            self.assertEqual((inner.run_id, inner.run_dir), ('run-42', Path(self.directory.name) / 'run-42'))
            inner.finish()
            self.assertIs(get_agent_run_logger(), outer_logger)
            outer.finish()
        self.assertEqual(inner_instrumentor.calls, [])
        self.assertFalse((Path(self.directory.name) / 'run-43').exists())

    def test_a_trace_sink_factory_that_raises_is_reported_once_and_the_run_is_still_logged(self):
        observability = self.observability(FakeTraceSinkFactory(error=ConnectionError('langfuse is not running')))
        with redirect_stdout(self.terminal):
            logger = observability.start('seo-pipeline', phase='analyze')
            self.assertTrue(logger.enabled)
            self.assertEqual(len(logger.sinks), 1)
            observability.finish()
        self.assertEqual(self.terminal.getvalue().count('tracing is off for this run (ConnectionError: langfuse is not running)'), 1)
        self.assertEqual(len(self.logged_events()), 2)

    def test_a_failure_while_starting_never_reaches_the_agent(self):
        instrumentor = RecordingInstrumentor(fail_on_install=True)
        observability = self.observability(instrumentor=instrumentor)
        listeners_before = list(step_logger.LOG_LISTENERS)
        with redirect_stdout(self.terminal):
            logger = observability.start('seo-pipeline', phase='analyze')
            observability.finish()
        self.assertFalse(logger.enabled)
        self.assertFalse(get_agent_run_logger().enabled)
        self.assertEqual(step_logger.LOG_LISTENERS, listeners_before)
        self.assertEqual(instrumentor.calls, ['install', 'uninstall'])
        self.assertIn('WARNING: agent run observability: the run log could not be started', self.terminal.getvalue())
        self.assertIn('RuntimeError: cannot patch tools', self.terminal.getvalue())

    def test_console_sink_is_added_only_when_switched_on(self):
        with redirect_stdout(self.terminal):
            quiet = self.observability()
            self.assertEqual(len(quiet.start('seo-pipeline', phase='all').sinks), 1)
            quiet.finish()
            talkative = self.observability(console=True)
            logger = talkative.start('seo-pipeline', phase='all')
            self.assertEqual([type(sink).__name__ for sink in logger.sinks], ['JsonlFileLogSink', 'ConsoleLogSink'])
            with logger.span(SpanKind.WORKFLOW_NODE, 'onpage.load'):
                pass
            talkative.finish()
        self.assertIn('NODE  > onpage.load', self.terminal.getvalue())

    def test_default_collaborators_come_from_the_settings(self):
        observability = AgentRunObservability(self.settings(tool_call_limit=9))
        self.assertIsInstance(observability.tool_call_instrumentor, ToolCallInstrumentor)
        self.assertEqual(observability.tool_call_instrumentor.call_limit, 9)
        self.assertTrue(callable(observability.trace_sink_factory.create))


if __name__ == '__main__':
    unittest.main()
