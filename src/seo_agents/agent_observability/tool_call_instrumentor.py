"""ToolCallInstrumentor: log every call of every registered tool as a 'tool_call' span, without touching the tools.

The tools of the agent are the classes in TOOL_CLASSES (shared/config/agent_tool_registry.py). For the length of a
run, `install()` replaces each public method of each tool class by a wrapper that calls the original method inside

    logger.span(SpanKind.TOOL_CALL, '<tool>.<method>',                       e.g. 'content_writer.write'
                input=<the arguments by name, summarized>,
                attributes={'tool', 'method', 'tool_class', 'agent_key'})    agent_key: the workflow node that called

and records a summary of the return value as the span output. `uninstall()` puts every original attribute back.

Which attributes are wrapped:
    - plain methods, static methods and class methods whose name does not start with '_', and __call__;
    - defined on the tool class itself, or inherited from a base class of the same code base (ContentWriter
      inherits write() from ValidatedSkillWriter). An inherited method is wrapped on the tool class only; the base
      class stays untouched;
    - never properties, nested classes, class constants, abstract methods, generator functions or async functions,
      and nothing of a Protocol class.

Flood control: some tools are called thousands of times in one run. Each tool method gets full events for its first
`call_limit` calls (SEO_RUN_LOG_TOOL_CALL_LIMIT); later calls run without events and are only counted. `uninstall()`
writes one 'tool_calls_suppressed' point per method that went over the limit.

Nothing here can change what a tool does: arguments and return value pass through, an exception is raised again
unchanged (the span records status 'error'), and when the process-wide logger is disabled the wrapper calls the
original method directly.

    ToolCallInstrumentor(tool_names=None, load_tool_class=None, call_limit=DEFAULT_TOOL_CALL_LIMIT)
    ToolMethodCallBudget       thread-safe counter: which calls of one tool method still get full events
    InstrumentedToolMethod     one replaced attribute (what uninstall() needs to restore it)
"""

from dataclasses import dataclass
import functools
import inspect
import threading
import types

from seo_agents.shared.config.agent_tool_registry import TOOL_CLASSES, tool_class
from seo_agents.shared.errors.error_reporting import describe_error
from seo_agents.shared.observability.agent_run_event import PointKind, SpanKind
from seo_agents.shared.observability.agent_run_logger import get_agent_run_logger
from seo_agents.shared.observability.observability_settings import DEFAULT_TOOL_CALL_LIMIT
from seo_agents.shared.observability.workflow_node_logging import current_agent_key
from seo_agents.shared.workflow_support.step_logger import write_line

NOT_DEFINED_ON_TOOL_CLASS = object()   # the wrapped method was inherited: uninstall() deletes the wrapper
INSTRUMENTED_MARKER = 'is_tool_call_logging_wrapper'
UNSUMMARIZABLE = '<could not be summarized>'


class ToolMethodCallBudget:
    """Counts the calls of one tool method during a run and says which of them still get full events."""

    def __init__(self, call_limit):
        self.call_limit = call_limit
        self.calls = 0
        self.lock = threading.Lock()

    def take_detailed_call(self):
        """Count one call; True while the method is within its limit of fully logged calls."""
        with self.lock:
            self.calls += 1
            return self.calls <= self.call_limit

    def suppressed_calls(self):
        """How many calls ran without their own events."""
        with self.lock:
            return max(0, self.calls - self.call_limit)


@dataclass(frozen=True)
class InstrumentedToolMethod:
    """One attribute replaced by install(): where it lives and what uninstall() puts back."""

    tool_name: str
    tool_class: type
    method_name: str
    original_attribute: object     # the exact object from the class __dict__, or NOT_DEFINED_ON_TOOL_CLASS
    budget: ToolMethodCallBudget


class ToolCallInstrumentor:
    """`install()` at the start of a run, `uninstall()` at its end (AgentRunObservability does both)."""

    def __init__(self, tool_names=None, load_tool_class=None, call_limit=DEFAULT_TOOL_CALL_LIMIT):
        """tool_names: the TOOL_CLASSES keys to instrument (default: all of them);
        load_tool_class(tool_name) -> the class (default: agent_tool_registry.tool_class, which imports it);
        call_limit: fully logged calls per tool method per run."""
        self.tool_names = tuple(TOOL_CLASSES) if tool_names is None else tuple(tool_names)
        self.load_tool_class = load_tool_class or tool_class
        self.call_limit = call_limit
        self.instrumented_methods = []
        self.installed = False
        self.reported_problems = set()
        self.lock = threading.Lock()

    # ------------------------------------------------------------------ install / uninstall
    def install(self):
        """Wrap the public methods of every tool class. A second call without uninstall() changes nothing."""
        with self.lock:
            if self.installed:
                return
            for tool_name in self.tool_names:
                self.instrument_tool_safely(tool_name)
            self.installed = True

    def uninstall(self):
        """Report the calls that ran without events, then restore every original attribute."""
        with self.lock:
            if not self.installed:
                return
            self.report_suppressed_calls()
            for method in reversed(self.instrumented_methods):
                self.restore(method)
            self.instrumented_methods = []
            self.installed = False

    def instrument_tool_safely(self, tool_name):
        """Instrument one tool; a class that cannot be imported or patched is skipped and reported once."""
        try:
            self.instrument_tool_class(tool_name, self.load_tool_class(tool_name))
        except Exception as error:  # noqa: BLE001 - one unavailable tool must not stop the run or the other tools
            self.report_once(tool_name, 'WARNING: tool calls of ' + tool_name + ' are not logged: '
                             + describe_error(error, 200))

    def instrument_tool_class(self, tool_name, cls):
        if getattr(cls, '_is_protocol', False):
            return   # a Protocol only describes an interface; there is nothing to call
        for method_name, attribute, defined_on_tool_class in self.public_method_attributes(cls):
            function = attribute.__func__ if isinstance(attribute, (staticmethod, classmethod)) else attribute
            if not self.can_be_wrapped(function):
                continue
            budget = ToolMethodCallBudget(self.call_limit)
            receives_instance_or_class = not isinstance(attribute, staticmethod)
            wrapper = self.logged_tool_method(tool_name, cls, method_name, function, receives_instance_or_class, budget)
            setattr(cls, method_name, type(attribute)(wrapper) if isinstance(attribute, (staticmethod, classmethod))
                    else wrapper)
            self.instrumented_methods.append(InstrumentedToolMethod(
                tool_name, cls, method_name, attribute if defined_on_tool_class else NOT_DEFINED_ON_TOOL_CLASS, budget))

    @staticmethod
    def restore(method):
        if method.original_attribute is NOT_DEFINED_ON_TOOL_CLASS:
            delattr(method.tool_class, method.method_name)
        else:
            setattr(method.tool_class, method.method_name, method.original_attribute)

    # ------------------------------------------------------------------ which attributes are tool methods
    @staticmethod
    def public_method_attributes(cls):
        """(name, raw class attribute, defined on `cls` itself) for every public method of a tool class: its own,
        then those inherited from base classes of the same top-level package (never from `object`, the standard
        library or a third-party base class)."""
        package = cls.__module__.partition('.')[0]
        seen_names, methods = set(), []
        for owner in cls.__mro__:   # the class itself first, then its base classes
            same_code_base = owner.__module__.partition('.')[0] == package
            for name, attribute in vars(owner).items():
                if name in seen_names:
                    continue   # hidden by an attribute of the same name closer to the tool class
                seen_names.add(name)
                is_public = not name.startswith('_') or name == '__call__'
                is_method = isinstance(attribute, (types.FunctionType, staticmethod, classmethod))
                if same_code_base and is_public and is_method:
                    methods.append((name, attribute, owner is cls))
        return methods

    @staticmethod
    def can_be_wrapped(function):
        """True for an ordinary function. Skipped: abstract methods, generator and async functions (their work
        happens after the call returns, so a span around the call would measure nothing), anything that is not a
        plain function, and a wrapper this class already installed (a tool class that subclasses another tool)."""
        return (isinstance(function, types.FunctionType)
                and not getattr(function, '__isabstractmethod__', False)
                and not getattr(function, INSTRUMENTED_MARKER, False)
                and not inspect.isgeneratorfunction(function)
                and not inspect.iscoroutinefunction(function)
                and not inspect.isasyncgenfunction(function))

    # ------------------------------------------------------------------ the wrapper
    def logged_tool_method(self, tool_name, cls, method_name, function, receives_instance_or_class, budget):
        """The replacement of one tool method: same name, signature and behaviour, plus a 'tool_call' span."""
        span_name = tool_name + '.' + method_name
        parameter_names = self.parameter_names_of(function)

        @functools.wraps(function)
        def call_tool_method(*arguments, **keyword_arguments):
            logger = get_agent_run_logger()
            if not logger.enabled or not budget.take_detailed_call():
                return function(*arguments, **keyword_arguments)
            attributes = {'tool': tool_name, 'method': method_name, 'tool_class': cls.__name__}
            agent_key = current_agent_key()
            if agent_key:
                attributes['agent_key'] = agent_key
            call_input = self.summarize_safely(logger, self.arguments_by_name(
                parameter_names, arguments[1:] if receives_instance_or_class else arguments, keyword_arguments,
                skip_first_name=receives_instance_or_class))
            with logger.span(SpanKind.TOOL_CALL, span_name, input=call_input, attributes=attributes) as span:
                result = function(*arguments, **keyword_arguments)
                span.set_output(self.summarize_safely(logger, result))
                return result

        setattr(call_tool_method, INSTRUMENTED_MARKER, True)
        return call_tool_method

    @staticmethod
    def parameter_names_of(function):
        """The positional parameter names of a function, in order ('self' included); () when they cannot be read."""
        try:
            parameters = inspect.signature(function).parameters.values()
        except (TypeError, ValueError):
            return ()
        positional_kinds = (inspect.Parameter.POSITIONAL_ONLY, inspect.Parameter.POSITIONAL_OR_KEYWORD)
        return tuple(parameter.name for parameter in parameters if parameter.kind in positional_kinds)

    @staticmethod
    def arguments_by_name(parameter_names, positional_arguments, keyword_arguments, skip_first_name):
        """{'skill': 'page-plan', 'packet': {...}}: positional arguments under their parameter names (self / cls
        left out), keyword arguments as given. Extra positional arguments (*args) go under 'arg<position>'."""
        names = parameter_names[1:] if skip_first_name else parameter_names
        named = {}
        for position, value in enumerate(positional_arguments):
            named[names[position] if position < len(names) else 'arg' + str(position)] = value
        named.update(keyword_arguments)
        return named

    @staticmethod
    def summarize_safely(logger, value):
        """A small JSON-safe copy of `value` made here, in the calling thread, before the logger sees it: a value
        that cannot be summarized (another thread is changing it, a property raises) must never fail the tool call."""
        try:
            return logger.summarizer.summarize(value)
        except Exception:  # noqa: BLE001 - the summary is for the log only
            return UNSUMMARIZABLE

    # ------------------------------------------------------------------ reporting
    def report_suppressed_calls(self):
        logger = get_agent_run_logger()
        for method in self.instrumented_methods:
            suppressed = method.budget.suppressed_calls()
            if suppressed:
                logger.point(PointKind.TOOL_CALLS_SUPPRESSED, method.tool_name + '.' + method.method_name,
                             message=str(suppressed) + ' more calls ran without their own events (the first '
                             + str(self.call_limit) + ' are logged in full)',
                             attributes={'tool': method.tool_name, 'method': method.method_name,
                                         'suppressed_calls': suppressed})

    def report_once(self, key, message):
        if key not in self.reported_problems:
            self.reported_problems.add(key)
            write_line(message)
