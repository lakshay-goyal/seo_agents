"""Log every LangGraph workflow node as a 'workflow_node' span, without changing the node.

A workflow wires its graph like this (one visible line per node):

    graph.add_node(node.name, logged_workflow_node('keyword_research', node.name, node))

`logged_workflow_node` returns a function that LangGraph treats exactly like `node`, and that runs `node` inside

    get_agent_run_logger().span(SpanKind.WORKFLOW_NODE, 'keyword_research.load',
                                attributes={'workflow': 'keyword_research', 'node': 'load',
                                            'agent_key': 'keyword_research.load'})

While the node runs, `current_agent_key()` returns its agent key (the node's key in AGENT_TOOLS of
shared/config/agent_tool_registry.py), so a tool call can record which node made it. A thread pool started inside a
node does not inherit that value (Python context variables are per thread), so `current_agent_key()` is None there.

Why the returned function looks like the node: LangGraph reads a node's signature and type hints to decide what to
pass (`config`, `writer`, `store`, `runtime`), which state schema the node reads and whether it is async.
functools.wraps copies the name, the annotations and `__wrapped__`, and inspect.signature() follows `__wrapped__`,
so LangGraph sees the node's own parameters; the wrapper then forwards whatever arguments LangGraph passes.

    logged_workflow_node(workflow, node_name, node, agent_key=None)   the wrapper (sync and async nodes); its
                                                                      `workflow_node_span_attributes` holds the
                                                                      workflow, node and agent_key it logs
    current_agent_key()                                               agent key of the node running now, or None
    workflow_node_span(logger, span_name, attributes)                 the span + agent key of one node run
    summarize_node_update(update)                                     what the span records as output

When no run is configured the process-wide logger is disabled and the wrapper calls the node directly.
"""

from contextlib import contextmanager
from contextvars import ContextVar
import functools
import inspect

from seo_agents.shared.observability.agent_run_event import SpanKind
from seo_agents.shared.observability.agent_run_logger import get_agent_run_logger

# The agent key of the workflow node the current thread is running; None outside any node.
CURRENT_AGENT_KEY = ContextVar('seo_agents_current_agent_key', default=None)


def current_agent_key():
    """The AGENT_TOOLS key of the workflow node running now (None outside a node and on worker threads)."""
    return CURRENT_AGENT_KEY.get()


def logged_workflow_node(workflow, node_name, node, agent_key=None):
    """A callable for `graph.add_node(node_name, ...)` that runs `node` inside a 'workflow_node' span.

    workflow    'codebase_exploration' | 'site_model' | 'keyword_research' | 'keyword_research.page_loop' | 'onpage'
                | 'offpage'
    node_name   the graph node name; the span is named '<workflow>.<node_name>'
    node        a function, a bound method or an object with __call__ (sync or async)
    agent_key   the node's key in AGENT_TOOLS when it is not '<workflow>.<node_name>' (collectors use bare names)

    Arguments and the return value (a state update dict, a Command, a list of Send) pass through untouched.
    A LangChain Runnable (for example a compiled sub-graph) and a generator function are returned as they are:
    LangGraph does not call those like a plain function, so they get no span.
    """
    if is_langchain_runnable(node) or is_generator_callable(node):
        return node
    span_name = workflow + '.' + node_name
    attributes = {'workflow': workflow, 'node': node_name, 'agent_key': agent_key or span_name}
    # The function whose signature and type hints LangGraph reads: the node itself, or __call__ of a node object.
    inspected_function = node if inspect.isroutine(node) else node.__call__

    if is_async_callable(node):
        @functools.wraps(inspected_function)
        async def run_logged_node(*arguments, **keyword_arguments):
            logger = get_agent_run_logger()
            if not logger.enabled:
                return await node(*arguments, **keyword_arguments)
            with workflow_node_span(logger, span_name, attributes) as span:
                update = await node(*arguments, **keyword_arguments)
                span.set_output(summarize_node_update(update))
                return update
    else:
        @functools.wraps(inspected_function)
        def run_logged_node(*arguments, **keyword_arguments):
            logger = get_agent_run_logger()
            if not logger.enabled:
                return node(*arguments, **keyword_arguments)
            with workflow_node_span(logger, span_name, attributes) as span:
                update = node(*arguments, **keyword_arguments)
                span.set_output(summarize_node_update(update))
                return update

    run_logged_node.__name__ = node_name
    run_logged_node.workflow_node_span_attributes = attributes   # readable by tests that check the wiring of a graph
    return run_logged_node


@contextmanager
def workflow_node_span(logger, span_name, attributes):
    """Open the 'workflow_node' span of one node run; inside the block current_agent_key() names this node.
    An exception from the node finishes the span with status 'error' and is raised again unchanged."""
    token = CURRENT_AGENT_KEY.set(attributes['agent_key'])
    try:
        with logger.span(SpanKind.WORKFLOW_NODE, span_name, attributes=attributes) as span:
            yield span
    finally:
        CURRENT_AGENT_KEY.reset(token)


def summarize_node_update(update):
    """What a node returned, small enough for one log line: the state keys it updated, never their values
    (a workflow state holds whole reports and page sources)."""
    if update is None:
        return None
    if isinstance(update, dict):
        return {'updated_state_keys': sorted(str(key) for key in update)}
    if isinstance(update, (list, tuple)):
        return {'returned': type(update).__name__, 'items': len(update)}
    return {'returned': type(update).__name__}


def is_async_callable(node):
    """True for `async def` functions and objects whose __call__ is `async def` (the same test LangGraph uses)."""
    return inspect.iscoroutinefunction(node) or inspect.iscoroutinefunction(getattr(node, '__call__', None))


def is_generator_callable(node):
    """True for (async) generator functions and objects whose __call__ is one: LangGraph streams those."""
    call = getattr(node, '__call__', None)
    return (inspect.isgeneratorfunction(node) or inspect.isasyncgenfunction(node)
            or inspect.isgeneratorfunction(call) or inspect.isasyncgenfunction(call))


def is_langchain_runnable(node):
    """True for LangChain Runnables (compiled graphs, chains). They are recognised by their `invoke` method because
    this package must not import LangChain."""
    return callable(getattr(node, 'invoke', None))
