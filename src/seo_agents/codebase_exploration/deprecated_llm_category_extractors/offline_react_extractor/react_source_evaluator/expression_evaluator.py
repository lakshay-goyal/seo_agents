"""ExpressionEvaluator: the value of one JS/TS expression node (literals, objects, members, operators), under a budget.

Calls go to CallExpressionEvaluator and JSX elements to JsxElementEvaluator; anything else becomes UNKNOWN plus a
coverage gap. evaluate() dispatches on the node type through EVALUATORS_BY_NODE_TYPE, one method per node family.
Part of the DEPRECATED opt-in path (offline mode='static' of deprecated_llm_category_extractors/).
"""

import html
import json
import re

from seo_agents.codebase_exploration.deprecated_llm_category_extractors.offline_react_extractor.react_source_evaluator.evaluated_values import UNKNOWN, EvaluatedJsFunction, EvaluatedFetchResponse, UnknownEvaluatedValue
from seo_agents.codebase_exploration.deprecated_llm_category_extractors.offline_react_extractor.react_source_evaluator.tree_sitter_node_access import child_node_by_field_name, node_source_text


MAX_EVALUATED_EXPRESSIONS = 200000


class ExpressionEvaluator:
    """Evaluates expression nodes; `evaluated_expression_count` is the per-engine expression budget counter.

    evaluate() counts the node against the budget, then dispatches on the node type through
    EVALUATORS_BY_NODE_TYPE (one method per node family; the one place to support a new node type)."""

    def __init__(self, engine):
        self.engine = engine
        self.evaluated_expression_count = 0

    def evaluate(self, node, env, module):
        if node is None:
            return UNKNOWN
        self.evaluated_expression_count += 1
        if self.evaluated_expression_count > MAX_EVALUATED_EXPRESSIONS:
            self.engine.gap(module.path, node, 'expression_budget_exceeded')
            return UNKNOWN
        evaluator = self.EVALUATORS_BY_NODE_TYPE.get(node.type)
        if evaluator is None:
            self.engine.gap(module.path, node, 'unsupported_expression:' + node.type)
            return UNKNOWN
        return evaluator(self, node, env, module)

    def _evaluate_wrapped(self, node, env, module):
        """( x ), {x} in JSX, `x as T`, `x!`: the inner expression (an unknown JSX expression is a gap)."""
        children = node.named_children
        value = self.evaluate(children[0], env, module) if children else None
        if node.type == 'jsx_expression' and isinstance(value, UnknownEvaluatedValue):
            self.engine.gap(module.path, node, 'unresolved_rendered_expression')
        return value

    def _evaluate_string(self, node, env, module):
        raw = node_source_text(node)
        if node.type == 'string_fragment':
            return raw
        try:
            return json.loads(raw) if raw.startswith('"') else bytes(raw[1:-1], 'utf-8').decode('unicode_escape') if '\\' in raw else raw[1:-1]
        except (ValueError, UnicodeError):
            return raw[1:-1]

    def _evaluate_number(self, node, env, module):
        return float(node_source_text(node)) if '.' in node_source_text(node) else int(node_source_text(node))

    def _evaluate_keyword_literal(self, node, env, module):
        return {'true': True, 'false': False, 'null': None, 'undefined': None}[node.type]

    def _evaluate_identifier(self, node, env, module):
        return env.get(node_source_text(node), UNKNOWN)

    def _evaluate_template_string(self, node, env, module):
        result = []
        for child in node.named_children:
            value = self.evaluate(child.named_children[0], env, module) if child.type == 'template_substitution' else node_source_text(child)
            if isinstance(value, UnknownEvaluatedValue):
                return UNKNOWN
            result.append(str(value))
        return ''.join(result)

    def _evaluate_array(self, node, env, module):
        return [self.evaluate(c, env, module) for c in node.named_children]

    def _evaluate_object(self, node, env, module):
        value = {}
        for child in node.named_children:
            if child.type == 'pair':
                key = child_node_by_field_name(child, 'key')
                value[node_source_text(key).strip('"\'')] = self.evaluate(child_node_by_field_name(child, 'value'), env, module)
            elif child.type == 'shorthand_property_identifier':
                value[node_source_text(child)] = env.get(node_source_text(child), UNKNOWN)
            elif child.type == 'spread_element':
                part = self.evaluate(child.named_children[0], env, module)
                if isinstance(part, dict):
                    value.update(part)
        return value

    def _evaluate_function(self, node, env, module):
        return EvaluatedJsFunction(node, env, module)

    def _evaluate_member_access(self, node, env, module):
        """obj.key / obj[key] on dicts, EvaluatedFetchResponse.ok, .length and integer indexes; else UNKNOWN."""
        obj = self.evaluate(child_node_by_field_name(node, 'object'), env, module)
        key_node = child_node_by_field_name(node, 'property') or child_node_by_field_name(node, 'index')
        key = node_source_text(key_node) if node.type == 'member_expression' else self.evaluate(key_node, env, module)
        if isinstance(obj, dict):
            return obj.get(key, UNKNOWN)
        if isinstance(obj, EvaluatedFetchResponse):
            return True if key == 'ok' else UNKNOWN
        if isinstance(obj, (list, str)) and key == 'length':
            return len(obj)
        if isinstance(obj, (list, str)) and isinstance(key, int):
            return obj[key] if -len(obj) <= key < len(obj) else UNKNOWN
        return UNKNOWN

    def _evaluate_ternary(self, node, env, module):
        condition = self.evaluate(child_node_by_field_name(node, 'condition'), env, module)
        if isinstance(condition, UnknownEvaluatedValue):
            self.engine.gap(module.path, node, 'unresolved_condition')
            return UNKNOWN
        return self.evaluate(child_node_by_field_name(node, 'consequence') if condition else child_node_by_field_name(node, 'alternative'), env, module)

    def _evaluate_binary(self, node, env, module):
        """&&, ||, ?? short-circuit; ===, ==, !==, !=, +, >, < on known values; anything else UNKNOWN."""
        left_node, right_node = child_node_by_field_name(node, 'left'), child_node_by_field_name(node, 'right')
        left = self.evaluate(left_node, env, module)
        op = node_source_text(child_node_by_field_name(node, 'operator'))
        if op == '&&':
            return self.evaluate(right_node, env, module) if left else left
        if op in {'||', '??'}:
            return left if (left is not None and not isinstance(left, UnknownEvaluatedValue) if op == '??' else bool(left)) else self.evaluate(right_node, env, module)
        right = self.evaluate(right_node, env, module)
        if isinstance(left, UnknownEvaluatedValue) or isinstance(right, UnknownEvaluatedValue):
            return UNKNOWN
        try:
            return {'===': lambda: left == right, '==': lambda: left == right, '!==': lambda: left != right, '!=': lambda: left != right, '+': lambda: left + right, '>': lambda: left > right, '<': lambda: left < right}.get(op, lambda: UNKNOWN)()
        except (TypeError, ValueError):
            return UNKNOWN

    def _evaluate_unary(self, node, env, module):
        value = self.evaluate(child_node_by_field_name(node, 'argument'), env, module)
        return not bool(value) if node_source_text(node).startswith('!') else UNKNOWN

    def _evaluate_call(self, node, env, module):
        return self.engine.call_evaluator.call(node, env, module)

    def _evaluate_jsx_element(self, node, env, module):
        return self.engine.jsx_element_evaluator.evaluate_element(node, env, module)

    def _evaluate_jsx_text(self, node, env, module):
        return html.unescape(re.sub(r'\s+', ' ', node_source_text(node)))

    def _evaluate_not_interpreted(self, node, env, module):
        """Comments and regex literals: UNKNOWN without a gap."""
        return UNKNOWN

    # Registry: tree-sitter node type -> evaluator method (node types not listed are an `unsupported_expression` gap).
    EVALUATORS_BY_NODE_TYPE = {
        **dict.fromkeys(('parenthesized_expression', 'jsx_expression', 'as_expression', 'non_null_expression'), _evaluate_wrapped),
        **dict.fromkeys(('string', 'string_fragment'), _evaluate_string),
        'number': _evaluate_number,
        **dict.fromkeys(('true', 'false', 'null', 'undefined'), _evaluate_keyword_literal),
        **dict.fromkeys(('identifier', 'shorthand_property_identifier'), _evaluate_identifier),
        'template_string': _evaluate_template_string,
        'array': _evaluate_array,
        'object': _evaluate_object,
        **dict.fromkeys(('arrow_function', 'function_expression'), _evaluate_function),
        **dict.fromkeys(('member_expression', 'subscript_expression'), _evaluate_member_access),
        'ternary_expression': _evaluate_ternary,
        'binary_expression': _evaluate_binary,
        'unary_expression': _evaluate_unary,
        'call_expression': _evaluate_call,
        **dict.fromkeys(('jsx_element', 'jsx_self_closing_element'), _evaluate_jsx_element),
        'jsx_text': _evaluate_jsx_text,
        **dict.fromkeys(('comment', 'regex'), _evaluate_not_interpreted),
    }
