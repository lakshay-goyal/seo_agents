"""Parse literal JS/TS metadata declarations (Next `metadata`, `useSeoMeta`, `useHead`, Remix `meta`...) with tree-sitter.

Literal strings become `{'__str__': value, 'line', 'col'}`, objects `{'__obj__': True, ...}`, anything else
`{'__expr__': source text}`, so the metadata API step can tell an editable literal from a computed value.
metadata_literal_with_line_col() converts one node, dispatching on its node type through
METADATA_LITERAL_BUILDER_BY_NODE_TYPE; metadata_objects() finds the declarations in one file.
"""

from __future__ import annotations

import re
from pathlib import PurePosixPath

from seo_agents.codebase_exploration.source_code_analysis.source_parsing.element_index.tree_sitter_parser_cache import PROCESS_TREE_SITTER_PARSER_CACHE


def char_col(node, data):
    line_start = node.start_byte - node.start_point.column
    return len(data[line_start:node.start_byte].decode('utf-8', 'replace'))


def _node_text(node, data):
    """The source text of a tree-sitter node."""
    return data[node.start_byte:node.end_byte].decode('utf-8', 'replace')


def _string_with_line_col(node, data):
    """A quoted string literal -> {'__str__': value, 'line', 'col'}."""
    return {'__str__': _node_text(node, data)[1:-1], 'line': node.start_point.row + 1, 'col': char_col(node, data)}


def _template_string_with_line_col(node, data):
    """A template string without `${...}` -> a string literal; with a substitution -> NOT_A_LITERAL (an expression)."""
    if any(c.type == 'template_substitution' for c in node.named_children):
        return NOT_A_LITERAL
    return _string_with_line_col(node, data)


def _object_with_line(node, data):
    """An object literal -> {'__obj__': True, 'line', key: value...}; shorthand `{title}` keys become expressions."""
    result = {'__obj__': True, 'line': node.start_point.row + 1}
    for pair in node.named_children:
        if pair.type == 'pair':
            key = pair.child_by_field_name('key')
            value = pair.child_by_field_name('value')
            if key is not None and value is not None:
                result[_node_text(key, data).strip('\'"')] = metadata_literal_with_line_col(value, data)
        elif pair.type == 'shorthand_property_identifier':
            result[_node_text(pair, data)] = {'__expr__': _node_text(pair, data), 'line': pair.start_point.row + 1, 'col': char_col(pair, data)}
    return result


def _array_as_plain_list(node, data):
    """An array literal -> a plain Python list of its elements (comments skipped)."""
    return [metadata_literal_with_line_col(child, data) for child in node.named_children if child.type != 'comment']


def _unwrapped_first_child(node, data):
    """`x satisfies T` / `x as T` / `(x)` -> the value of x; NOT_A_LITERAL when the wrapper has no child."""
    if not node.named_children:
        return NOT_A_LITERAL
    return metadata_literal_with_line_col(node.named_children[0], data)


# Returned by a builder that declines its node: the node is then recorded as an expression.
NOT_A_LITERAL = object()

# tree-sitter node type -> literal builder (builder(node, data) -> value, or NOT_A_LITERAL). Any other type is an expression.
METADATA_LITERAL_BUILDER_BY_NODE_TYPE = {
    'string': _string_with_line_col,
    'template_string': _template_string_with_line_col,
    'object': _object_with_line,
    'array': _array_as_plain_list,
    'satisfies_expression': _unwrapped_first_child,
    'as_expression': _unwrapped_first_child,
    'parenthesized_expression': _unwrapped_first_child,
}


def metadata_literal_with_line_col(node, data):
    """tree-sitter node -> python value with line/col positions for strings (no depth limit).

    Strings -> {'__str__', 'line', 'col'}, objects -> {'__obj__': True, 'line', ...}, arrays -> plain lists, type
    wrappers are unwrapped, anything else -> {'__expr__': source text, 'line', 'col'}.
    Compare script_literal_constants.constant_literal_with_spans_and_refs (byte spans, `__arr__`, `__ref__`, depth 12)."""
    builder = METADATA_LITERAL_BUILDER_BY_NODE_TYPE.get(node.type)
    value = builder(node, data) if builder is not None else NOT_A_LITERAL
    if value is not NOT_A_LITERAL:
        return value
    return {'__expr__': _node_text(node, data)[:300], 'line': node.start_point.row + 1, 'col': char_col(node, data)}


def metadata_objects(path, source, cache):
    """Literal metadata declarations in one script/SFC file."""
    if path in cache:
        return cache[path]
    found = []
    suffix = PurePosixPath(path).suffix
    blocks = []
    if suffix in {'.vue', '.svelte', '.astro'}:
        for match in re.finditer(r'<script\b[^>]*>(.*?)</script>', source, re.S):
            blocks.append((match.group(1), source[:match.start(1)].count('\n')))
        fm = re.match(r'\s*---\n(.*?)\n---', source, re.S)
        if fm:
            blocks.append((fm.group(1), source[:fm.start(1)].count('\n')))
    elif suffix in {'.js', '.jsx', '.ts', '.tsx', '.mjs'}:
        blocks.append((source, 0))
    for code, offset in blocks:
        if not re.search(r'metadata|useSeoMeta|useHead|definePageMeta|useServerSeoMeta|\bmeta\b|setTitle|updateTag|addTag|head\s*\(', code, re.I):
            continue
        language = 'tsx' if suffix in {'.tsx', '.astro'} else 'ts' if suffix in {'.ts', '.vue'} else 'js'
        data = code.encode()
        tree = PROCESS_TREE_SITTER_PARSER_CACHE.parser_for(language).parse(data).root_node
        text = lambda n: data[n.start_byte:n.end_byte].decode('utf-8', 'replace')
        stack = [tree]
        while stack:
            node = stack.pop()
            stack.extend(node.named_children)
            if node.type == 'variable_declarator':
                name = node.child_by_field_name('name')
                value = node.child_by_field_name('value')
                if name is not None and value is not None and text(name) in {'metadata', 'meta', 'head', 'seo'}:
                    found.append(('next-metadata' if text(name) == 'metadata' else 'export-' + text(name), _first_literal(value, data), offset))
            elif node.type == 'call_expression':
                function = node.child_by_field_name('function')
                fname = text(function) if function is not None else ''
                args = node.child_by_field_name('arguments')
                first = args.named_children[0] if args is not None and args.named_children else None
                short = fname.split('.')[-1]
                if short in {'useSeoMeta', 'useServerSeoMeta', 'useHead', 'useServerHead', 'definePageMeta', 'updateTag', 'addTag', 'setTitle'} and first is not None:
                    found.append((short, metadata_literal_with_line_col(first, data), offset))
            elif node.type in {'function_declaration', 'method_definition'}:
                name = node.child_by_field_name('name')
                if name is not None and text(name) in {'generateMetadata', 'meta', 'head', 'Head'}:
                    body = node.child_by_field_name('body')
                    returned = _returned_literal(body, data) if body is not None else None
                    found.append(('function-' + text(name), returned or {'__expr__': text(name) + '()', 'line': node.start_point.row + 1, 'col': 0}, offset))
    cache[path] = found
    return found


def _first_literal(node, data):
    if node.type in {'arrow_function', 'function_expression', 'function'}:
        body = node.child_by_field_name('body')
        if body is not None and body.type in {'object', 'array', 'parenthesized_expression'}:
            return metadata_literal_with_line_col(body, data)
        return _returned_literal(body, data) if body is not None else None
    return metadata_literal_with_line_col(node, data)


def _returned_literal(body, data):
    stack = [body]
    while stack:
        node = stack.pop()
        if node.type == 'return_statement' and node.named_children:
            return metadata_literal_with_line_col(node.named_children[0], data)
        if node.type not in {'function_declaration', 'arrow_function', 'function_expression'} or node is body:
            stack.extend(reversed(node.named_children))
    return None


def string_at(obj, *keys):
    value = obj
    for key in keys:
        if isinstance(value, dict) and key in value:
            value = value[key]
        else:
            return None
    return value if isinstance(value, dict) and ('__str__' in value or '__expr__' in value) else None
