"""FunctionInvoker: run the body of an EvaluatedJsFunction (component or plain function) with bound arguments, under a depth budget.

Only declarations, returns, literal-condition `if`s and local-fetch `useEffect`s are interpreted; DOM effects and event
listeners are ignored. Each statement goes through STATEMENT_RULES_IN_PRIORITY_ORDER (the first rule whose node
type matches interprets it; other statements are skipped).
Part of the DEPRECATED opt-in path (offline mode='static' of deprecated_llm_category_extractors/).
"""

from collections.abc import Callable
from dataclasses import dataclass

from seo_agents.codebase_exploration.deprecated_llm_category_extractors.offline_react_extractor.react_source_evaluator.evaluated_values import UNKNOWN, EvaluatedJsFunction, UnknownEvaluatedValue
from seo_agents.codebase_exploration.deprecated_llm_category_extractors.offline_react_extractor.react_source_evaluator.tree_sitter_node_access import child_node_by_field_name, node_source_text, walk
from seo_agents.shared.workflow_support.ordered_rule_chain import first_matching_rule


MAX_CALL_DEPTH = 80
# A statement rule returns this when the function keeps running (any other value is the function's return value).
CONTINUE_WITH_NEXT_STATEMENT = object()


def _declare_variables(invoker, statement, env, function):
    invoker.engine.pattern_binder.declare(statement, env, function.module)
    return CONTINUE_WITH_NEXT_STATEMENT


def _return_value(invoker, statement, env, function):
    evaluate = invoker.engine.expression_evaluator.evaluate
    return evaluate(statement.named_children[0], env, function.module) if statement.named_children else None


def _literal_condition_if(invoker, statement, env, function):
    """A known condition picks one branch; a `return` directly inside it ends the function."""
    evaluate = invoker.engine.expression_evaluator.evaluate
    condition = evaluate(child_node_by_field_name(statement, 'condition'), env, function.module)
    if not isinstance(condition, UnknownEvaluatedValue):
        branch = child_node_by_field_name(statement, 'consequence') if condition else child_node_by_field_name(statement, 'alternative')
        if branch:
            statements = branch.named_children if branch.type == 'statement_block' else [branch]
            for st in statements:
                if st.type == 'return_statement':
                    return evaluate(st.named_children[0], env, function.module) if st.named_children else None
    return CONTINUE_WITH_NEXT_STATEMENT


def _expression_statement(invoker, statement, env, function):
    evaluate = invoker.engine.expression_evaluator.evaluate
    call = statement.named_children[0]
    # Interpret only local fetch effects; ignore DOM effects and event listeners.
    if node_source_text(child_node_by_field_name(call, 'function')) == 'useEffect':
        if any(n.type == 'call_expression' and node_source_text(child_node_by_field_name(n, 'function')) == 'fetch' for n in walk(call)):
            args_node = child_node_by_field_name(call, 'arguments')
            invoker.invoke(evaluate(args_node.named_children[0], env, function.module), [])
    else:
        evaluate(call, env, function.module)
    return CONTINUE_WITH_NEXT_STATEMENT


@dataclass(frozen=True)
class StatementRule:
    """One statement type the invoker interprets.

    matches(statement) -> truthy for the covered node types; apply(invoker, statement, env, function) ->
    CONTINUE_WITH_NEXT_STATEMENT, or the value the function returns."""

    name: str
    matches: Callable[[object], object]
    apply: Callable[[object, object, dict, object], object]


STATEMENT_RULES_IN_PRIORITY_ORDER = (
    StatementRule('const / let / var declaration',
                  matches=lambda statement: statement.type in {'lexical_declaration', 'variable_declaration'},
                  apply=_declare_variables),
    StatementRule('return', matches=lambda statement: statement.type == 'return_statement', apply=_return_value),
    StatementRule('if with a literal condition', matches=lambda statement: statement.type == 'if_statement',
                  apply=_literal_condition_if),
    StatementRule('expression statement (local fetch useEffect or a call)',
                  matches=lambda statement: statement.type == 'expression_statement', apply=_expression_statement),
)


class FunctionInvoker:
    """Invokes Functions; `call_depth` counts nested invocations (a gap past MAX_CALL_DEPTH)."""

    def __init__(self, engine):
        self.engine = engine
        self.call_depth = 0

    def invoke(self, function, args, component=False):
        if not isinstance(function, EvaluatedJsFunction):
            return UNKNOWN
        engine = self.engine
        evaluate = engine.expression_evaluator.evaluate
        self.call_depth += 1
        if self.call_depth > MAX_CALL_DEPTH:
            self.call_depth -= 1
            engine.gap(function.module.path, function.node, 'component_or_function_depth_limit')
            return UNKNOWN
        try:
            env = dict(function.env)
            params = child_node_by_field_name(function.node, 'parameters')
            params = params.named_children if params else [child_node_by_field_name(function.node, 'parameter')]
            for index, pattern in enumerate(params):
                engine.pattern_binder.bind(pattern, args[index] if index < len(args) else UNKNOWN, env, function.module)
            body = child_node_by_field_name(function.node, 'body')
            if body.type != 'statement_block':
                return evaluate(body, env, function.module)
            for statement in body.named_children:
                rule = first_matching_rule(STATEMENT_RULES_IN_PRIORITY_ORDER, statement)
                if rule:
                    outcome = rule.apply(self, statement, env, function)
                    if outcome is not CONTINUE_WITH_NEXT_STATEMENT:
                        return outcome
            return None
        finally:
            self.call_depth -= 1
