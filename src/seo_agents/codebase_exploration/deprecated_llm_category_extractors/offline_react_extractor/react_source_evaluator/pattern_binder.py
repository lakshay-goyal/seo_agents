"""PatternBinder: bind a value to a destructuring pattern and declare `const` / `let` / `var` variables.

`useState` declarations are modelled (initial value or the current UI-state override, plus an EvaluatedStateSetter); state setters
are never called as real JavaScript. bind() goes through PATTERN_RULES_IN_PRIORITY_ORDER (identifier, default value,
array pattern, object pattern: the first rule whose node type matches binds; other patterns bind nothing).
Part of the DEPRECATED opt-in path (offline mode='static' of deprecated_llm_category_extractors/).
"""

from collections.abc import Callable
from dataclasses import dataclass

from seo_agents.codebase_exploration.deprecated_llm_category_extractors.offline_react_extractor.react_source_evaluator.evaluated_values import UNKNOWN, EvaluatedJsFunction, EvaluatedStateSetter, UnknownEvaluatedValue
from seo_agents.codebase_exploration.deprecated_llm_category_extractors.offline_react_extractor.react_source_evaluator.tree_sitter_node_access import child_node_by_field_name, node_source_text
from seo_agents.shared.workflow_support.ordered_rule_chain import first_matching_rule


def _bind_identifier(binder, pattern, value, env, module):
    env[node_source_text(pattern)] = value


def _bind_with_default(binder, pattern, value, env, module):
    """`name = default`: the default is evaluated only when the incoming value is unknown."""
    left = child_node_by_field_name(pattern, 'left') or pattern.named_children[0]
    right = child_node_by_field_name(pattern, 'right') or pattern.named_children[-1]
    binder.bind(left, binder.engine.expression_evaluator.evaluate(right, env, module) if isinstance(value, UnknownEvaluatedValue) else value, env, module)


def _bind_array_pattern(binder, pattern, value, env, module):
    for index, child in enumerate(pattern.named_children):
        binder.bind(child, value[index] if isinstance(value, (list, tuple)) and index < len(value) else UNKNOWN, env, module)


def _bind_object_pattern(binder, pattern, value, env, module):
    for child in pattern.named_children:
        if child.type == 'pair_pattern':
            key = node_source_text(child_node_by_field_name(child, 'key'))
            binder.bind(child_node_by_field_name(child, 'value'), value.get(key, UNKNOWN) if isinstance(value, dict) else UNKNOWN, env, module)
        else:
            key = node_source_text(child.named_children[0]) if child.type == 'object_assignment_pattern' else node_source_text(child)
            binder.bind(child, value.get(key, UNKNOWN) if isinstance(value, dict) else UNKNOWN, env, module)


@dataclass(frozen=True)
class PatternRule:
    """One destructuring pattern type.

    matches(pattern) -> truthy for the covered node types; apply(binder, pattern, value, env, module) writes names."""

    name: str
    matches: Callable[[object], object]
    apply: Callable[[object, object, object, dict, object], None]


PATTERN_RULES_IN_PRIORITY_ORDER = (
    PatternRule('identifier', matches=lambda pattern: pattern.type in {'identifier', 'shorthand_property_identifier_pattern'},
                apply=_bind_identifier),
    PatternRule('default value (`a = 1`)',
                matches=lambda pattern: pattern.type in {'assignment_pattern', 'object_assignment_pattern'},
                apply=_bind_with_default),
    PatternRule('array pattern (`[a, b]`)', matches=lambda pattern: pattern.type == 'array_pattern',
                apply=_bind_array_pattern),
    PatternRule('object pattern (`{a, b: c}`)', matches=lambda pattern: pattern.type == 'object_pattern',
                apply=_bind_object_pattern),
)


class PatternBinder:
    """Writes names into an environment dict: identifiers, defaults, array and object patterns, declarations."""

    def __init__(self, engine):
        self.engine = engine

    def bind(self, pattern, value, env, module):
        if not pattern:
            return
        rule = first_matching_rule(PATTERN_RULES_IN_PRIORITY_ORDER, pattern)
        if rule:
            rule.apply(self, pattern, value, env, module)

    def declare(self, node, env, module):
        engine = self.engine
        for decl in node.named_children:
            if decl.type != 'variable_declarator':
                continue
            pattern, value_node = child_node_by_field_name(decl, 'name'), child_node_by_field_name(decl, 'value')
            # State setters are modeled, never called as real JavaScript.
            if value_node and value_node.type == 'call_expression' and node_source_text(child_node_by_field_name(value_node, 'function')) == 'useState' and pattern.type == 'array_pattern':
                names = pattern.named_children
                name = node_source_text(names[0])
                args = child_node_by_field_name(value_node, 'arguments').named_children
                initial = engine.expression_evaluator.evaluate(args[0], env, module) if args else UNKNOWN
                if isinstance(initial, EvaluatedJsFunction):
                    initial = UNKNOWN
                env[name] = engine.state_overrides.get(name, initial)
                if len(names) > 1:
                    env[node_source_text(names[1])] = EvaluatedStateSetter(env, name)
            else:
                self.bind(pattern, engine.expression_evaluator.evaluate(value_node, env, module), env, module)
