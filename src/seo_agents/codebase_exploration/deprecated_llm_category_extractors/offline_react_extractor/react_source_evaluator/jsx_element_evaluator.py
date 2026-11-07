"""JsxElementEvaluator: evaluate one JSX element into an EvaluatedJsxElement, composing components and resolving router primitives.

Capitalised tags invoke their component EvaluatedJsFunction with props; next/link, next/image, next/head and React Router
primitives get built-in meaning (BUILTIN_COMPONENT_RULES_IN_PRIORITY_ORDER: the first matching rule either renders the
component as an HTML tag or returns its value; an unknown component is a gap); `onClick` handlers are only scanned for
literal state changes (UI states), never run.
Part of the DEPRECATED opt-in path (offline mode='static' of deprecated_llm_category_extractors/).
"""

from collections.abc import Callable
from dataclasses import dataclass

from seo_agents.codebase_exploration.deprecated_llm_category_extractors.offline_react_extractor.react_source_evaluator.evaluated_values import UNKNOWN, EvaluatedJsxElement, EvaluatedJsFunction, EvaluatedStateSetter, UnknownEvaluatedValue
from seo_agents.codebase_exploration.deprecated_llm_category_extractors.offline_react_extractor.react_source_evaluator.tree_sitter_node_access import child_node_by_field_name, node_source_text, walk
from seo_agents.shared.workflow_support.ordered_rule_chain import first_matching_rule


@dataclass(frozen=True)
class BuiltinComponentRule:
    """One built-in component (next/image, next/link, next/head, React Router primitives) and what it means.

    matches(component, tag) -> truthy for this built-in. Then either render_as_tag (keep evaluating the element as
    that HTML tag) or result(attrs, children) (the value returned instead of an EvaluatedJsxElement)."""

    name: str
    matches: Callable[[object, str], object]
    render_as_tag: str | None = None
    result: Callable[[dict, list], object] | None = None


BUILTIN_COMPONENT_RULES_IN_PRIORITY_ORDER = (
    BuiltinComponentRule('next/image -> <Image>', matches=lambda component, tag: component == ('builtin', 'next/image'),
                         render_as_tag='Image'),
    BuiltinComponentRule('React Router <Route> -> its element', matches=lambda component, tag: component == ('builtin', 'Route'),
                         result=lambda attrs, children: attrs.get('element', children)),
    BuiltinComponentRule('<Routes> / <BrowserRouter> / <StrictMode> -> children',
                         matches=lambda component, tag: any(component == ('builtin', name) for name in ('Routes', 'BrowserRouter', 'StrictMode')),
                         result=lambda attrs, children: children),
    BuiltinComponentRule('next/link -> <a>', matches=lambda component, tag: component == ('builtin', 'next/link'),
                         render_as_tag='a'),
    BuiltinComponentRule('next/head or <Head> -> <head>',
                         matches=lambda component, tag: component == ('builtin', 'next/head') or tag == 'Head',
                         render_as_tag='head'),
)


class JsxElementEvaluator:
    """Turns JSX element nodes into EvaluatedJsxElement values (or a component's rendered value)."""

    def __init__(self, engine):
        self.engine = engine

    def evaluate_element(self, node, env, module):
        """One JSX element -> an EvaluatedJsxElement (or a component's rendered value), in named steps:
        skip a <Route> for another URL, evaluate attributes, evaluate children, render a capitalised component
        (or map a built-in to its HTML tag), then build the element."""
        opening = child_node_by_field_name(node, 'open_tag') or node
        name_node = child_node_by_field_name(opening, 'name')
        tag = node_source_text(name_node)
        if self._is_route_for_another_url(opening, tag, env, module):
            return None
        attrs, unresolved = self._evaluate_attributes(opening, env, module)
        children = self._evaluate_children(node, env, module)
        if not tag:
            return children
        if tag[0].isupper():
            rendered, value_or_tag = self._render_component(node, tag, attrs, children, env, module)
            if rendered:
                return value_or_tag
            tag = value_or_tag
        return self._build_element(node, tag, attrs, unresolved, children, env, module)

    def _is_route_for_another_url(self, opening, tag, env, module):
        """True for a React Router <Route> whose literal `path` is not the URL being evaluated."""
        engine = self.engine
        primitive = env.get(tag)
        if primitive == ('builtin', 'Route'):
            route_path = next((a for a in opening.named_children if a.type == 'jsx_attribute' and node_source_text(a.named_children[0]) == 'path'), None)
            if route_path and len(route_path.named_children) > 1:
                value = engine.expression_evaluator.evaluate(route_path.named_children[1], env, module)
                if isinstance(value, str) and value != engine.url:
                    return True
        return False

    def _evaluate_attributes(self, opening, env, module):
        """(attrs, unresolved attribute names): known values kept, functions dropped, UNKNOWN values listed."""
        evaluate = self.engine.expression_evaluator.evaluate
        attrs, unresolved = {}, []
        for attr in opening.named_children:
            if attr.type != 'jsx_attribute':
                continue
            key = node_source_text(attr.named_children[0])
            value = evaluate(attr.named_children[1], env, module) if len(attr.named_children) > 1 else True
            if isinstance(value, UnknownEvaluatedValue):
                unresolved.append(key.lower())
            elif not isinstance(value, EvaluatedJsFunction):
                attrs[key] = value
            if key == 'onClick' and isinstance(value, EvaluatedJsFunction):
                self._record_click_state_changes(value, env, module)
        return attrs, unresolved

    def _record_click_state_changes(self, handler, env, module):
        """Discover state changes from literal click handlers, without executing handlers (engine.interactions)."""
        engine = self.engine
        evaluate = engine.expression_evaluator.evaluate
        for call in walk(handler.node):
            if call.type != 'call_expression':
                continue
            setter = evaluate(child_node_by_field_name(call, 'function'), env, module)
            arguments = child_node_by_field_name(call, 'arguments')
            if isinstance(setter, EvaluatedStateSetter) and arguments and arguments.named_children:
                new_value = evaluate(arguments.named_children[0], env, module)
                if isinstance(new_value, dict) and env.get('__component'):
                    engine.interactions.append((env['__component'], setter.name, new_value))

    def _evaluate_children(self, node, env, module):
        """The evaluated child nodes of a jsx_element (a self-closing element has none)."""
        evaluate = self.engine.expression_evaluator.evaluate
        children = []
        if node.type == 'jsx_element':
            for child in node.named_children:
                if child.type not in {'jsx_opening_element', 'jsx_closing_element'}:
                    children.append(evaluate(child, env, module))
        return children

    def _render_component(self, node, tag, attrs, children, env, module):
        """A capitalised tag: (True, rendered value) for a known component / value-returning built-in or an unknown
        component (a gap; its children); (False, html tag) for a built-in rendered as an HTML tag."""
        engine = self.engine
        component = env.get(tag, UNKNOWN)
        if isinstance(component, EvaluatedJsFunction):
            props = {**attrs, 'children': children}
            closure = dict(component.env)
            closure.update({'__instance': env.get('__instance', '') + '/' + str(node.start_byte), '__bindings': env.get('__bindings', [])})
            component = EvaluatedJsFunction(component.node, closure, component.module)
            closure['__component'] = (component, props)
            return True, engine.function_invoker.invoke(component, [props], component=True)
        rule = first_matching_rule(BUILTIN_COMPONENT_RULES_IN_PRIORITY_ORDER, component, tag)
        if not rule:
            engine.gap(module.path, node, 'unresolved_component:' + tag)
            return True, children
        if rule.render_as_tag is None:
            return True, rule.result(attrs, children)
        return False, rule.render_as_tag

    def _build_element(self, node, tag, attrs, unresolved, children, env, module):
        """The EvaluatedJsxElement: lower-cased attribute names, unresolved attributes recorded as a gap."""
        engine = self.engine
        attrs = {key.lower(): value for key, value in attrs.items()}
        if unresolved:
            attrs['unresolved_attributes'] = unresolved
            engine.gap(module.path, node, 'unresolved_attributes:' + ','.join(unresolved))
        return EvaluatedJsxElement(tag, attrs, children, str(module.path.relative_to(engine.repo)), node.start_point.row + 1,
                                   str(module.path.relative_to(engine.repo)) + ':' + str(node.start_byte) + env.get('__instance', ''),
                                   env.get('__bindings', []), engine.state)
