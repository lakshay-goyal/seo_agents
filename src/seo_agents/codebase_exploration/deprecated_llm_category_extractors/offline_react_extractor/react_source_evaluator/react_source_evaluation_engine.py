"""ReactSourceEvaluationEngine: the bounded, allowlisted interpreter of React syntax for one URL (no JavaScript execution).

Evaluates literal data, pure transformations, component composition and local public-file fetches; records every
unsupported value as a coverage gap. Browser and network side effects are never executed.
The engine holds the shared evaluation state (gaps, interactions, UI state, fetched files) and composes one
collaborator per job; the collaborators reach each other through the engine:

    source_module_loader.py        SourceModuleLoader: resolve an import path, load + cache SourceModules
    pattern_binder.py              PatternBinder: bind destructuring patterns, declare variables (useState modelled)
    function_invoker.py            FunctionInvoker: call an EvaluatedJsFunction / component body (depth budget)
    expression_evaluator.py        ExpressionEvaluator: evaluate one expression node (expression budget)
    call_expression_evaluator.py   CallExpressionEvaluator: allowlisted calls, fetch, list/string methods, setters
    jsx_element_evaluator.py       JsxElementEvaluator: JSX element -> EvaluatedJsxElement, component composition, routes

Part of the DEPRECATED opt-in path (offline mode='static' of deprecated_llm_category_extractors/).
"""

from pathlib import Path

from seo_agents.codebase_exploration.deprecated_llm_category_extractors.offline_react_extractor.react_source_evaluator.call_expression_evaluator import CallExpressionEvaluator
from seo_agents.codebase_exploration.deprecated_llm_category_extractors.offline_react_extractor.react_source_evaluator.expression_evaluator import ExpressionEvaluator
from seo_agents.codebase_exploration.deprecated_llm_category_extractors.offline_react_extractor.react_source_evaluator.function_invoker import FunctionInvoker
from seo_agents.codebase_exploration.deprecated_llm_category_extractors.offline_react_extractor.react_source_evaluator.jsx_element_evaluator import JsxElementEvaluator
from seo_agents.codebase_exploration.deprecated_llm_category_extractors.offline_react_extractor.react_source_evaluator.pattern_binder import PatternBinder
from seo_agents.codebase_exploration.deprecated_llm_category_extractors.offline_react_extractor.react_source_evaluator.source_module_loader import SourceModuleLoader


class ReactSourceEvaluationEngine:
    """Shared evaluation state for one URL of one repository, plus the collaborators that interpret the source.

    Each collaborator is built as collaborator_class(engine), in this order: module loader, pattern binder, function
    invoker, expression evaluator, call evaluator, JSX element evaluator. Pass a class to swap one (defaults below)."""

    def __init__(self, repo, url='/', *, module_loader_class=SourceModuleLoader, pattern_binder_class=PatternBinder,
                 function_invoker_class=FunctionInvoker, expression_evaluator_class=ExpressionEvaluator,
                 call_evaluator_class=CallExpressionEvaluator, jsx_element_evaluator_class=JsxElementEvaluator):
        self.repo, self.url = Path(repo).resolve(), url
        self.gaps, self.interactions = [], []
        self.state_overrides = {}
        self.state = 'initial'
        self.dependencies = []
        self.current_data_source = None
        self.module_loader = module_loader_class(self)
        self.pattern_binder = pattern_binder_class(self)
        self.function_invoker = function_invoker_class(self)
        self.expression_evaluator = expression_evaluator_class(self)
        self.call_evaluator = call_evaluator_class(self)
        self.jsx_element_evaluator = jsx_element_evaluator_class(self)

    @property
    def modules(self):
        """Resolved file path -> SourceModule (None while the module is still loading: an import cycle)."""
        return self.module_loader.modules

    def gap(self, path, node, reason):
        """Record one coverage gap (file, line, reason) once."""
        record = {'file': str(path.relative_to(self.repo)), 'line': node.start_point.row + 1 if node else 1, 'reason': reason}
        if record not in self.gaps:
            self.gaps.append(record)

    def module(self, path):
        """The SourceModule of `path` (loaded and cached on first use)."""
        return self.module_loader.load(path)

    def evaluate(self, node, env, module):
        """The value of one expression node in `env` (UNKNOWN when it is not interpreted)."""
        return self.expression_evaluator.evaluate(node, env, module)

    def invoke(self, function, args, component=False):
        """Call an EvaluatedJsFunction (component or plain function) with `args`; UNKNOWN for anything else."""
        return self.function_invoker.invoke(function, args, component=component)
