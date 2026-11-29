"""Literal `const` declarations and i18n namespaces of one JS/TS source, for the data-flow pass.

`collect_literal_constants` fills a per-file `consts` dict: name -> literal value with spans (strings, substitution-free
templates, objects, arrays), plus `__i18n_ns__` (`const t = useTranslations('Hero')` -> {'t': 'Hero'}) and
`__declared__` (redeclared names are dropped: not a single source of truth).
Each value comes from constant_literal_with_spans_and_refs(), which dispatches on the node type through
CONSTANT_LITERAL_BUILDER_BY_NODE_TYPE.
"""

from __future__ import annotations

import re

from seo_agents.codebase_exploration.source_code_analysis.source_parsing.element_index.script_source_positions import has_template_substitution

I18N_HOOK = re.compile(r'(?:^|\.)(?:useTranslations|getTranslations|useTranslation|getTranslation|useI18n|useIntl|withTranslation|getFixedT)$')


MAX_LITERAL_DEPTH = 12

# Returned by a builder that declines its node: the node is then recorded as an expression.
NOT_A_LITERAL = object()


def _string_with_span(positions, node, depth):
    """A quoted string literal -> {'__str__': value, **inner span}."""
    return {'__str__': positions.node_text(node)[1:-1], **positions.inner_span(node)}


def _template_string_with_span(positions, node, depth):
    """A template string without `${...}` -> a string literal; with one -> an expression with value_origin."""
    if not has_template_substitution(node):
        return _string_with_span(positions, node, depth)
    return {'__expr__': positions.node_text(node)[:300], 'value_origin': 'expression', **positions.span(node.start_byte, node.end_byte)}


def _object_with_span(positions, node, depth):
    """An object literal -> {'__obj__': True, **span, key: value...} (keys whose value is None are left out)."""
    text = positions.node_text
    result = {'__obj__': True, **positions.span(node.start_byte, node.end_byte)}
    for pair in node.named_children:
        if pair.type == 'pair':
            key, value = pair.child_by_field_name('key'), pair.child_by_field_name('value')
            if key is not None and value is not None:
                parsed = constant_literal_with_spans_and_refs(positions, value, depth + 1)
                if parsed is not None:
                    result[text(key).strip('\'"`')] = parsed
    return result


def _array_with_span(positions, node, depth):
    """An array literal -> {'__arr__': [values], **span} (comments skipped)."""
    return {'__arr__': [constant_literal_with_spans_and_refs(positions, c, depth + 1) for c in node.named_children if c.type != 'comment'],
            **positions.span(node.start_byte, node.end_byte)}


def _unwrapped_first_child(positions, node, depth):
    """`x satisfies T` / `x as T` / `(x)` / `x!` -> the value of x; NOT_A_LITERAL when the wrapper has no child."""
    if not node.named_children:
        return NOT_A_LITERAL
    return constant_literal_with_spans_and_refs(positions, node.named_children[0], depth + 1)


def _identifier_reference(positions, node, depth):
    """A bare identifier -> {'__ref__': name, **span} (resolved later against the file's constants)."""
    return {'__ref__': positions.node_text(node), **positions.span(node.start_byte, node.end_byte)}


# tree-sitter node type -> literal builder (builder(positions, node, depth) -> value, or NOT_A_LITERAL).
# Any other type is an expression.
CONSTANT_LITERAL_BUILDER_BY_NODE_TYPE = {
    'string': _string_with_span,
    'template_string': _template_string_with_span,
    'object': _object_with_span,
    'array': _array_with_span,
    'satisfies_expression': _unwrapped_first_child,
    'as_expression': _unwrapped_first_child,
    'parenthesized_expression': _unwrapped_first_child,
    'non_null_expression': _unwrapped_first_child,
    'identifier': _identifier_reference,
}


def constant_literal_with_spans_and_refs(positions, node, depth=0):
    """Literal JS value with byte spans: strings, substitution-free templates, objects, arrays (`__arr__`), identifier
    references (`__ref__`), anything else `__expr__`. None for a missing node or deeper than MAX_LITERAL_DEPTH.
    Compare js_metadata_literal_parser.metadata_literal_with_line_col (line/col, plain lists, no refs, no depth limit)."""
    if node is None or depth > MAX_LITERAL_DEPTH:
        return None
    builder = CONSTANT_LITERAL_BUILDER_BY_NODE_TYPE.get(node.type)
    value = builder(positions, node, depth) if builder is not None else NOT_A_LITERAL
    if value is not NOT_A_LITERAL:
        return value
    return {'__expr__': positions.node_text(node)[:300], **positions.span(node.start_byte, node.end_byte)}


def collect_literal_constants(positions, root, consts):
    """Add every literal `const`/`let` declaration and i18n-hook namespace under `root` to `consts` (in place)."""
    text = positions.node_text
    namespaces = consts.setdefault('__i18n_ns__', {})
    seen_names = consts.setdefault('__declared__', {})
    stack = [root]
    while stack:
        node = stack.pop()
        stack.extend(node.named_children)
        if node.type != 'variable_declarator':
            continue
        name, value = node.child_by_field_name('name'), node.child_by_field_name('value')
        if name is None or value is None:
            continue
        if value.type in {'call_expression', 'await_expression'}:
            call = value if value.type == 'call_expression' else next((c for c in value.named_children if c.type == 'call_expression'), None)
            function = call.child_by_field_name('function') if call is not None else None
            if function is not None and I18N_HOOK.search(text(function)):
                args = call.child_by_field_name('arguments')
                first = next((c for c in (args.named_children if args else []) if c.type == 'string'), None)
                namespace = text(first)[1:-1] if first is not None else ''
                if name.type == 'identifier':
                    namespaces[text(name)] = namespace
                elif name.type == 'object_pattern':
                    for child in name.named_children:
                        label = text(child).split(':')[-1].strip()
                        if child.type in {'shorthand_property_identifier_pattern', 'pair_pattern'} and label in {'t', 'translate', 'formatMessage'}:
                            namespaces[label] = namespace
            continue
        if name.type != 'identifier':
            continue
        parsed = constant_literal_with_spans_and_refs(positions, value)
        if parsed is None or not any(k in parsed for k in ('__str__', '__obj__', '__arr__')):
            continue
        label = text(name)
        seen_names[label] = seen_names.get(label, 0) + 1
        if seen_names[label] > 1:
            consts.pop(label, None)  # shadowed / redeclared: not a single source of truth
            continue
        consts[label] = parsed
