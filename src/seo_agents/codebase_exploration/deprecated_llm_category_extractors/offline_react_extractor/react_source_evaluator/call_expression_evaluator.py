"""CallExpressionEvaluator: interpret one allowlisted call expression; everything else is a `call_not_allowlisted` gap.

Allowlist: String / encodeURIComponent, createPortal, local public-file `fetch` (EvaluatedJsPromise / EvaluatedFetchResponse modelled),
Object.entries, `.map` / `.flatMap` over known lists, pure string / list methods (JS_STRING_LIST_METHODS_BY_NAME), EvaluatedJsFunction calls and
EvaluatedStateSetters. Remote fetches and browser APIs are never executed.
Part of the DEPRECATED opt-in path (offline mode='static' of deprecated_llm_category_extractors/).
"""

from dataclasses import dataclass
import json
import re
from urllib.parse import quote

from seo_agents.codebase_exploration.deprecated_llm_category_extractors.offline_react_extractor.react_source_evaluator.evaluated_values import UNKNOWN, EvaluatedJsFunction, EvaluatedJsPromise, EvaluatedFetchResponse, EvaluatedStateSetter, UnknownEvaluatedValue
from seo_agents.codebase_exploration.deprecated_llm_category_extractors.offline_react_extractor.react_source_evaluator.tree_sitter_node_access import child_node_by_field_name, node_source_text


NOT_HANDLED = object()  # a call step returns this to pass the call to the next step (None / UNKNOWN are real values)


@dataclass(frozen=True)
class AllowlistedCall:
    """One call expression being evaluated: its nodes, evaluated arguments, callee text, environment and module."""

    node: object
    fn: object
    args_node: object
    args: list
    name: str
    env: dict
    module: object


# ---------------------------------------------------------------- pure JS string / list methods
# Each takes (call, obj) for a known str / list `obj` and returns the method's value, or NOT_HANDLED when the
# receiver type does not fit (e.g. join on a str).
def _js_slice(call, obj):
    """str / list .slice(start, end)."""
    args = call.args
    return obj[slice(args[0] if args else 0, args[1] if len(args) > 1 else None)]


def _js_join(call, obj):
    """list.join(separator = ',')."""
    if not isinstance(obj, list):
        return NOT_HANDLED
    args = call.args
    return (args[0] if args else ',').join(str(v) for v in obj)


def _js_split(call, obj):
    """str.split(separator); a regex separator is treated as a blank-line paragraph split."""
    if not isinstance(obj, str):
        return NOT_HANDLED
    args_node = call.args_node
    arg_node = args_node.named_children[0] if args_node.named_children else None
    return re.split(r'\n\s*\n', obj) if arg_node and arg_node.type == 'regex' else obj.split(call.args[0])


def _js_trim(call, obj):
    """str.trim()."""
    if not isinstance(obj, str):
        return NOT_HANDLED
    return obj.strip()


def _js_starts_with(call, obj):
    """.startsWith(prefix)."""
    return obj.startswith(call.args[0])


def _js_ends_with(call, obj):
    """.endsWith(suffix)."""
    return obj.endswith(call.args[0])


def _js_pad_start(call, obj):
    """.padStart(width, fill = ' ')."""
    args = call.args
    return obj.rjust(args[0], args[1] if len(args) > 1 else ' ')


def _js_replace(call, obj):
    """.replace(string, replacement) once; three known regexes (front matter, trailing slash, list number); other regexes UNKNOWN."""
    args, args_node = call.args, call.args_node
    pattern = args_node.named_children[0]
    raw = node_source_text(pattern)
    if pattern.type == 'regex':
        if raw.startswith('/^---'):
            return re.sub(r'^---\s*\n[\s\S]*?\n---\s*\n', '', obj, count=1)
        if raw == r'/\/$/':
            return re.sub(r'/$', '', obj)
        if raw == r'/^\d+\. /':
            return re.sub(r'^\d+\. ', '', obj)
        return UNKNOWN
    return obj.replace(args[0], args[1], 1)


# Registry: JS method name -> its pure Python model (names are distinct, so lookup order does not matter).
# The one place to allow another string / list method (Open/Closed).
JS_STRING_LIST_METHODS_BY_NAME = {
    'slice': _js_slice,
    'join': _js_join,
    'split': _js_split,
    'trim': _js_trim,
    'startsWith': _js_starts_with,
    'endsWith': _js_ends_with,
    'padStart': _js_pad_start,
    'replace': _js_replace,
}


class CallExpressionEvaluator:
    """Evaluates call expressions and applies EvaluatedStateSetters (recording which fetched file the state came from)."""

    def __init__(self, engine):
        self.engine = engine

    def call(self, node, env, module):
        """The value of one call expression: arguments first, then the first allowlisted call step that handles it
        (CALL_STEPS_IN_PRIORITY_ORDER), else a call to a known EvaluatedJsFunction / EvaluatedStateSetter, else UNKNOWN + a gap."""
        fn = child_node_by_field_name(node, 'function')
        args_node = child_node_by_field_name(node, 'arguments')
        evaluate = self.engine.expression_evaluator.evaluate
        args = [evaluate(n, env, module) for n in args_node.named_children] if args_node else []
        call = AllowlistedCall(node, fn, args_node, args, node_source_text(fn), env, module)
        for step in self.CALL_STEPS_IN_PRIORITY_ORDER:
            value = step(self, call)
            if value is not NOT_HANDLED:
                return value
        return self._call_function_or_setter(call)

    def _string_conversion(self, call):
        """String(x) / encodeURIComponent(x) of a known value."""
        args = call.args
        if call.name in {'String', 'encodeURIComponent'}:
            return (str(args[0]) if call.name == 'String' else quote(str(args[0]), safe='')) if args and not isinstance(args[0], UnknownEvaluatedValue) else UNKNOWN
        return NOT_HANDLED

    def _create_portal(self, call):
        """createPortal(children, ...) renders its children."""
        if call.name == 'createPortal':
            return call.args[0] if call.args else None
        return NOT_HANDLED

    def _local_public_fetch(self, call):
        """fetch('/file') of a file under public/: an EvaluatedJsPromise of its EvaluatedFetchResponse (records the data source); else a gap."""
        engine, args = self.engine, call.args
        if call.name == 'fetch' and args and isinstance(args[0], str):
            path = (engine.repo / 'public' / args[0].lstrip('/')).resolve()
            if path.is_relative_to(engine.repo / 'public') and path.is_file():
                engine.current_data_source = str(path.relative_to(engine.repo))
                engine.dependencies.append(engine.current_data_source)
                return EvaluatedJsPromise(EvaluatedFetchResponse(path.read_text()))
            engine.gap(call.module.path, call.node, 'remote_or_missing_fetch_not_executed')
            return UNKNOWN
        return NOT_HANDLED

    def _regex_test(self, call):
        """/regex/.test(s): only the numbered-list regex is evaluated."""
        fn, args = call.fn, call.args
        if fn.type == 'member_expression' and child_node_by_field_name(fn, 'object').type == 'regex' and node_source_text(child_node_by_field_name(fn, 'property')) == 'test':
            if node_source_text(child_node_by_field_name(fn, 'object')) == r'/^\d+\. /m' and args and isinstance(args[0], str):
                return bool(re.search(r'^\d+\. ', args[0], re.M))
            return UNKNOWN
        return NOT_HANDLED

    def _object_entries(self, call):
        """Object.entries(known object)."""
        if call.name == 'Object.entries' and call.args and isinstance(call.args[0], dict):
            return list(map(list, call.args[0].items()))
        return NOT_HANDLED

    def _method_call(self, call):
        """obj.method(...): EvaluatedJsPromise then/catch, EvaluatedFetchResponse json/text, map/flatMap over a list, string / list methods."""
        fn = call.fn
        if fn.type != 'member_expression':
            return NOT_HANDLED
        obj = self.engine.expression_evaluator.evaluate(child_node_by_field_name(fn, 'object'), call.env, call.module)
        method = node_source_text(child_node_by_field_name(fn, 'property'))
        if isinstance(obj, EvaluatedJsPromise):
            if method == 'then' and call.args:
                result = self.engine.function_invoker.invoke(call.args[0], [obj.value]) if isinstance(call.args[0], EvaluatedJsFunction) else self.apply_setter(call.args[0], obj.value)
                return EvaluatedJsPromise(result)
            if method == 'catch':
                return obj
        if isinstance(obj, EvaluatedFetchResponse) and method in {'json', 'text'}:
            try:
                return json.loads(obj.value) if method == 'json' else obj.value
            except ValueError:
                return UNKNOWN
        if method in {'map', 'flatMap'} and isinstance(obj, list) and call.args and isinstance(call.args[0], EvaluatedJsFunction):
            return self._map_over_list(call, obj, method)
        if isinstance(obj, (str, list)):
            return self._string_or_list_method(call, obj, method)
        return NOT_HANDLED

    def _map_over_list(self, call, items, method):
        """items.map / flatMap(callback): one invocation per item (at most 10000), with per-item data bindings."""
        engine, env, node = self.engine, call.env, call.node
        values = []
        callback = call.args[0]
        if len(items) > 10000:
            engine.gap(call.module.path, node, 'list_expansion_limit_10000')
        for index, item in enumerate(items[:10000]):
            closure = dict(callback.env)
            closure['__instance'] = env.get('__instance', '') + f'/{node.start_byte}:{index}'
            root_name = node_source_text(child_node_by_field_name(call.fn, 'object')).split('.')[0]
            origin = env.get('__origins', {}).get(root_name)
            if origin:
                closure['__bindings'] = env.get('__bindings', []) + [{'file': origin, 'json_pointer': '/' + str(index)}]
            value = engine.function_invoker.invoke(EvaluatedJsFunction(callback.node, closure, callback.module), [item, index])
            values.extend(value if method == 'flatMap' and isinstance(value, list) else [value])
        return values

    def _string_or_list_method(self, call, obj, method):
        """The JS_STRING_LIST_METHODS_BY_NAME entry for `method` on a known str / list; NOT_HANDLED otherwise.
        A TypeError / ValueError / IndexError while applying it makes the value UNKNOWN."""
        js_method = JS_STRING_LIST_METHODS_BY_NAME.get(method)
        if js_method is None:
            return NOT_HANDLED
        try:
            return js_method(call, obj)
        except (TypeError, ValueError, IndexError):
            return UNKNOWN

    def _call_function_or_setter(self, call):
        """A known EvaluatedJsFunction is invoked, an EvaluatedStateSetter applied; other calls (except React hooks) are a gap."""
        engine = self.engine
        function = engine.expression_evaluator.evaluate(call.fn, call.env, call.module)
        if isinstance(function, EvaluatedJsFunction):
            return engine.function_invoker.invoke(function, call.args)
        if isinstance(function, EvaluatedStateSetter):
            return self.apply_setter(function, call.args[0] if call.args else None)
        if call.name not in {'useRef', 'useEffect', 'useState'}:
            engine.gap(call.module.path, call.node, 'call_not_allowlisted:' + call.name[:80])
        return UNKNOWN

    # Chain of Responsibility: the allowlisted call steps, first one that handles the call wins (former if-chain order).
    CALL_STEPS_IN_PRIORITY_ORDER = (
        _string_conversion,
        _create_portal,
        _local_public_fetch,
        _regex_test,
        _object_entries,
        _method_call,
    )

    def apply_setter(self, setter, value):
        engine = self.engine
        if isinstance(setter, EvaluatedStateSetter):
            setter.env[setter.name] = value
            if engine.current_data_source:
                setter.env.setdefault('__origins', {})[setter.name] = engine.current_data_source
                setter.env['__bindings'] = setter.env.get('__bindings', []) + [{'file': engine.current_data_source, 'json_pointer': ''}]
            return None
        return UNKNOWN
