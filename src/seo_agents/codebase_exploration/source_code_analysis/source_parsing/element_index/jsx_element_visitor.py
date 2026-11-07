"""Walk one JS/TS(X) syntax tree depth-first and emit element records and import refs, with loop / conditional context.

JsxElementVisitor carries a `scope` dict down the tree: `fn` (the enclosing function component), `loop` (inside a
`.map()` callback) and `cond` (inside a ternary / `&&` / `||` / `??` branch). Every JSX element becomes one record,
appended to the sink before its children (so records come out in source pre-order).
"""

from __future__ import annotations

import re

from seo_agents.codebase_exploration.source_code_analysis.source_parsing.element_index.element_record_fields import MAX_ELEMENTS_PER_FILE, element_id
from seo_agents.codebase_exploration.source_code_analysis.source_parsing.element_index.element_section_and_heading_inference import heading_level, section_for
from seo_agents.codebase_exploration.source_code_analysis.source_parsing.element_index.jsx_node_reader import JsxNodeReader


DYNAMIC_IMPORT_FUNCTIONS = {'import', 'require', 'lazy', 'React.lazy', 'defineAsyncComponent', 'dynamic'}
FUNCTION_COMPONENT_VALUE_TYPES = {'function_declaration', 'arrow_function', 'function_expression', 'function', 'method_definition', 'call_expression'}
CONDITIONAL_OPERATORS = {'&&', '||', '??'}
JSX_ELEMENT_TYPES = {'jsx_element', 'jsx_self_closing_element'}


class JsxElementVisitor:
    """Depth-first visitor over one script's tree: appends element records to `sink` and import refs to `refs`."""

    def __init__(self, file, positions, sink, refs, node_reader=None):
        self.file = file
        self.positions = positions
        self.sink = sink
        self.refs = refs
        self.node_reader = node_reader or JsxNodeReader(positions)
        self.element_count = 0

    # node type -> name of the method that visits it. Each handler returns True when it visited the node's children
    # itself (the walk stops there); False sends the node on to the shared final step in visit(): a JSX element is
    # recorded, anything else has its children visited with the same scope. Import / export nodes always continue.
    HANDLER_METHOD_BY_NODE_TYPE = {
        'import_statement': 'record_static_import_and_continue',
        'export_statement': 'record_static_import_and_continue',
        'call_expression': 'visit_call_expression',
        'function_declaration': 'visit_function_component',
        'variable_declarator': 'visit_function_component',
        'method_definition': 'visit_function_component',
        'ternary_expression': 'visit_ternary_expression',
        'binary_expression': 'visit_conditional_binary_expression',
    }

    def visit(self, node, parent, scope):
        """Visit `node` with the nearest element record `parent` and the inherited `scope`; recurse into children."""
        kind = node.type
        handler_name = self.HANDLER_METHOD_BY_NODE_TYPE.get(kind)
        if handler_name is not None and getattr(self, handler_name)(node, parent, scope):
            return
        if kind in JSX_ELEMENT_TYPES and self.element_count < MAX_ELEMENTS_PER_FILE:
            self.visit_jsx_element(node, kind, parent, scope)
            return
        for child in node.named_children:
            self.visit(child, parent, scope)

    def record_static_import_and_continue(self, node, parent, scope):
        """Record the import ref; False: the children are still visited by the shared final step."""
        self.record_static_import(node)
        return False

    def record_static_import(self, node):
        """`import x from './a'` / `export ... from './a'` -> an 'import' ref."""
        text = self.node_reader.text
        target = node.child_by_field_name('source')
        if target is not None:
            names = [text(c) for c in node.named_children if c.type == 'import_clause']
            line, _ = self.positions.node_start(node)
            self.refs.append({'file': self.file, 'line': line, 'kind': 'import', 'spec': text(target)[1:-1],
                              'names': names[:1][0][:200] if names else ''})

    def visit_call_expression(self, node, parent, scope):
        """Record dynamic imports; give a `.map()` callback loop scope. True when the children were visited here."""
        text = self.node_reader.text
        function = node.child_by_field_name('function')
        name = text(function) if function is not None else ''
        if name in DYNAMIC_IMPORT_FUNCTIONS:
            args = node.child_by_field_name('arguments')
            literal = next((c for c in (args.named_children if args else []) if c.type == 'string'), None)
            if literal is not None:
                line, _ = self.positions.node_start(node)
                self.refs.append({'file': self.file, 'line': line, 'kind': 'dynamic-import', 'spec': text(literal)[1:-1]})
        loop = self.node_reader.loop_context(node)
        if loop is None:
            return False
        for child in node.named_children:
            self.visit(child, parent, {**scope, 'loop': loop} if child.type == 'arguments' else scope)
        return True

    def visit_function_component(self, node, parent, scope):
        """A capitalised function / arrow / method: its elements belong to that component. True when visited here."""
        kind = node.type
        name_node = node.child_by_field_name('name')
        value = node.child_by_field_name('value') if kind == 'variable_declarator' else node
        label = self.node_reader.text(name_node) if name_node is not None else ''
        if re.match(r'[A-Z]', label) and value is not None and value.type in FUNCTION_COMPONENT_VALUE_TYPES:
            for child in node.named_children:  # function component: its elements belong to `label`
                self.visit(child, parent, {**scope, 'fn': label})
            return True
        return False

    def visit_ternary_expression(self, node, parent, scope):
        """`cond ? a : b`: the condition keeps the scope; each branch gets `cond` = {condition, branch then/else}.
        Always True (the children are visited here)."""
        condition = node.child_by_field_name('condition')
        label = self.node_reader.text(condition)[:160] if condition is not None else ''
        for child in node.named_children:
            if condition is not None and child.id == condition.id:
                self.visit(child, parent, scope)
            else:
                branch = 'then' if child.id == getattr(node.child_by_field_name('consequence'), 'id', None) else 'else'
                self.visit(child, parent, {**scope, 'cond': {'condition': label, 'branch': branch}})
        return True

    def visit_conditional_binary_expression(self, node, parent, scope):
        """`a && <X/>` (then) / `a || <X/>`, `a ?? <X/>` (else): the right side is conditional. True when visited here."""
        text = self.node_reader.text
        operator = node.child_by_field_name('operator')
        if operator is None or text(operator) not in CONDITIONAL_OPERATORS:
            return False
        left, right = node.child_by_field_name('left'), node.child_by_field_name('right')
        if left is not None:
            self.visit(left, parent, scope)
        if right is not None:
            self.visit(right, parent, {**scope, 'cond': {'condition': text(left)[:160] if left is not None else '',
                                                         'branch': 'then' if text(operator) == '&&' else 'else'}})
        return True

    def visit_jsx_element(self, node, kind, parent, scope):
        """Append the element's record, visit its children with it as parent, then add its descendant text fields."""
        record = self.element_record(node, kind, parent, scope)
        self.sink.append(record)
        self.element_count += 1
        for child in node.named_children:
            if child.type not in {'jsx_opening_element', 'jsx_closing_element'}:
                self.visit(child, record, scope)
        record.update(self.node_reader.descendant_text_fields(node))

    def element_record(self, node, kind, parent, scope):
        """The record of one JSX element: tag, kind, attributes, own text, parent / section and scope context."""
        reader = self.node_reader
        opening = node.child_by_field_name('open_tag') if kind == 'jsx_element' else node
        name_node = opening.child_by_field_name('name') if opening is not None else None
        name = reader.text(name_node) if name_node is not None else '#fragment'
        line, col = self.positions.node_start(opening if opening is not None else node)
        component = bool(re.match(r'[A-Z]', name)) or '.' in name
        attrs, spread = reader.opening_tag_attributes(opening)
        record = {'id': element_id(self.file, line, col, name), 'file': self.file, 'line': line, 'col': col,
                  'end_line': node.end_point.row + 1 + self.positions.line_offset, 'lang': 'jsx', 'tag': name,
                  'kind': 'component' if component else ('fragment' if name == '#fragment' else 'element'),
                  'attrs': attrs, 'text': [], 'parent': parent['id'] if parent else None,
                  'section': section_for(name.split('.')[-1], parent)}
        if spread:
            record['spread_props'] = True
        if scope.get('fn'):
            record['component_fn'] = scope['fn']
        if scope.get('loop'):
            record['in_loop'], record['loop'] = True, dict(scope['loop'])
        if scope.get('cond'):
            record['conditional'] = True
            record['condition'] = scope['cond']['condition']
            record['branch'] = scope['cond']['branch']
        level = heading_level(record)
        if level:
            record['heading_level'], record['heading_method'] = level
        if kind == 'jsx_element':
            record['text'] = reader.text_runs(node)[:40]
        return record
