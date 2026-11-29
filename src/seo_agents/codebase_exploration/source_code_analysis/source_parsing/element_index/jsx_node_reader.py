"""Read record fields out of single JSX/TSX tree-sitter nodes: attribute values, text runs, descendant text, loop context.

JsxNodeReader holds the positions of one script source and answers small questions about one node at a time; the
tree walk itself lives in jsx_element_visitor.py.
"""

from __future__ import annotations

from seo_agents.codebase_exploration.source_code_analysis.source_parsing.element_index.element_record_fields import MAX_TEXT, expression_facts, norm_text
from seo_agents.codebase_exploration.source_code_analysis.source_parsing.element_index.script_source_positions import has_template_substitution


LOOP_METHODS = {'map', 'flatMap', 'forEach'}
CALLBACK_NODE_TYPES = {'arrow_function', 'function_expression', 'function'}
TYPED_PARAMETER_NODE_TYPES = {'required_parameter', 'optional_parameter'}


class JsxNodeReader:
    """Field readers over the nodes of one parsed script source (spans come from its ScriptSourcePositions)."""

    def __init__(self, positions):
        self.positions = positions
        self.data = positions.data

    def text(self, node):
        return self.positions.node_text(node)

    def loop_context(self, call_node):
        """`items.map((item, i) => ...)` -> loop context for the callback body, or None for any other call."""
        text, pos = self.text, self.positions.node_start
        function = call_node.child_by_field_name('function')
        if function is None or function.type != 'member_expression':
            return None
        prop = function.child_by_field_name('property')
        if prop is None or text(prop) not in LOOP_METHODS:
            return None
        args = call_node.child_by_field_name('arguments')
        callback = next((c for c in (args.named_children if args else []) if c.type in CALLBACK_NODE_TYPES), None)
        if callback is None:
            return None
        params = []
        single = callback.child_by_field_name('parameter')
        if single is not None:
            params = [single]
        else:
            formal = callback.child_by_field_name('parameters')
            params = [p for p in (formal.named_children if formal else []) if p.type != 'comment']
        loop = {'source': text(function.child_by_field_name('object'))[:120], 'param': None, 'index': None, 'syntax': '.' + text(prop),
                'line': pos(call_node)[0]}
        if params:
            first = params[0]
            if first.type in TYPED_PARAMETER_NODE_TYPES and first.named_children:
                first = first.named_children[0]
            if first.type == 'identifier':
                loop['param'] = text(first)
            elif first.type == 'object_pattern':
                loop['destructure'] = [text(c).split(':')[0].strip() for c in first.named_children][:20]
        if len(params) > 1:
            second = params[1].named_children[0] if params[1].type in TYPED_PARAMETER_NODE_TYPES and params[1].named_children else params[1]
            if second.type == 'identifier':
                loop['index'] = text(second)
        return loop

    def opening_tag_attributes(self, opening):
        """(attrs, spread): every `name={value}` attribute of an opening tag, and whether it has a `{...props}` spread."""
        attrs, spread = {}, False
        for child in (opening.children if opening is not None else []):
            if child.type == 'jsx_attribute':
                parts = child.named_children
                attr_name = self.text(parts[0]) if parts else ''
                value = parts[1] if len(parts) > 1 else None
                attrs[attr_name] = {'flag': True} if value is None else self.attribute_value(value)
            elif child.type == 'jsx_expression':
                spread = True
        return attrs, spread

    def attribute_value(self, value):
        """A literal (with its exact span) for string values, else expression facts for `{...}` values."""
        text, where, inner = self.text, self.positions.span, self.positions.inner_span
        if value.type == 'string':
            return {'literal': text(value)[1:-1], **inner(value)}
        if value.type == 'jsx_expression':
            body = value.named_children[0] if value.named_children else None
            if body is not None and body.type == 'string':
                return {'literal': text(body)[1:-1], 'via': 'expression-string', **inner(body)}
            if body is not None and body.type == 'template_string' and not has_template_substitution(body):
                return {'literal': text(body)[1:-1], 'via': 'template-string', **inner(body)}
            info = expression_facts(text(value)) | where(value.start_byte, value.end_byte)
            if body is not None and body.type == 'template_string':
                info['value_origin'] = 'expression'
            return info
        return expression_facts(text(value)) | where(value.start_byte, value.end_byte)

    def text_runs(self, element_node):
        """The element's own direct text children: literal runs (with spans) and `{expression}` facts, in order."""
        text, where, inner, data = self.text, self.positions.span, self.positions.inner_span, self.data
        runs = []
        for child in element_node.named_children:
            if child.type == 'jsx_text':
                value = norm_text(text(child))
                if value:
                    raw = data[child.start_byte:child.end_byte]
                    start = child.start_byte + len(raw) - len(raw.lstrip())
                    runs.append({'literal': value, **where(start, start + len(raw.strip()))})
            elif child.type == 'jsx_expression':
                body = child.named_children[0] if child.named_children else None
                if body is not None and body.type in {'string', 'template_string'} and not has_template_substitution(body):
                    runs.append({'literal': norm_text(text(body)[1:-1]), 'via': 'expression-string', **inner(body)})
                elif body is not None and body.type != 'comment':
                    info = expression_facts(text(child)) | where(child.start_byte, child.end_byte)
                    if body.type == 'template_string':
                        info['value_origin'] = 'expression'
                    runs.append(info)
        return runs

    def descendant_text_fields(self, element_node):
        """`text_literal` + `contiguous` + (`text_span` or `segments`) for all visible text under an element ({} if none)."""
        where, data = self.positions.span, self.data
        fields = {}
        segments = self.descendant_segments(element_node)
        descendant = norm_text(' '.join(s[2] for s in segments))
        if descendant:
            fields['text_literal'] = descendant[:MAX_TEXT]
            if all(not data[prev[1]:nxt[0]].strip() for prev, nxt in zip(segments, segments[1:])):
                fields['contiguous'] = True
                fields['text_span'] = where(segments[0][0], segments[-1][1])
            else:
                fields['contiguous'] = False
                fields['segments'] = [{'text': norm_text(s[2]), **where(s[0], s[1])} for s in segments[:20]]
        return fields

    def descendant_segments(self, element_node):
        """(start_byte, end_byte, text) of every visible literal run under a JSX element, in source order."""
        data = self.data
        segments = []
        stack = [element_node]
        while stack:
            current = stack.pop()
            if current.type == 'jsx_text':
                raw = data[current.start_byte:current.end_byte]
                stripped = raw.strip()
                if stripped:
                    start = current.start_byte + len(raw) - len(raw.lstrip())
                    segments.append((start, start + len(stripped), stripped.decode('utf-8', 'replace')))
            elif current.type == 'jsx_expression':
                body = current.named_children[0] if current.named_children else None
                if body is not None and body.type == 'string':
                    value = data[body.start_byte + 1:body.end_byte - 1].decode('utf-8', 'replace')
                    if value.strip():
                        segments.append((body.start_byte + 1, body.end_byte - 1, value))
                continue
            elif current.type in {'jsx_opening_element', 'jsx_closing_element', 'jsx_attribute'}:
                continue
            stack.extend(reversed(current.named_children))
        return segments
