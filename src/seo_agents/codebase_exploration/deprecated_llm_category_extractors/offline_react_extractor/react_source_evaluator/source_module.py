"""SourceModule: one parsed JS/TS/JSX/TSX source file with its top-level environment, exports and default component.

Part of the DEPRECATED opt-in path (offline mode='static' of deprecated_llm_category_extractors/).
"""

import json

from tree_sitter import Language, Parser
import tree_sitter_javascript
import tree_sitter_typescript

from seo_agents.codebase_exploration.deprecated_llm_category_extractors.offline_react_extractor.react_source_evaluator.evaluated_values import UNKNOWN, EvaluatedJsFunction
from seo_agents.codebase_exploration.deprecated_llm_category_extractors.offline_react_extractor.react_source_evaluator.tree_sitter_node_access import child_node_by_field_name, node_source_text, walk


class SourceModule:
    """One source file: top-level functions and declarations, resolved imports, exports and the default component."""

    def __init__(self, engine, path):
        self.engine, self.path = engine, path
        data = path.read_bytes()
        language = tree_sitter_typescript.language_tsx() if path.suffix in {'.tsx', '.ts'} else tree_sitter_javascript.language()
        self.root = Parser(Language(language)).parse(data).root_node
        self.env = {'window': {'location': {'pathname': engine.url}}, '__bindings': [], '__instance': ''}
        self.default = None
        self.exports = {}
        if self.root.has_error:
            engine.gap(path, self.root, 'syntax_parse_error')
        # Register functions first so same-file component references can resolve.
        for outer in self.root.named_children:
            node = outer.named_children[-1] if outer.type == 'export_statement' and outer.named_children else outer
            if node.type in {'function_declaration', 'generator_function_declaration'}:
                name = node_source_text(child_node_by_field_name(node, 'name'))
                self.env[name] = EvaluatedJsFunction(node, self.env, self)
                if outer.type == 'export_statement':
                    self.exports[name] = self.env[name]
                    if 'default' in node_source_text(outer).split('function', 1)[0]:
                        self.default = self.env[name]
        for node in self.root.named_children:
            if node.type == 'import_statement':
                self.imports(node)
            elif node.type in {'lexical_declaration', 'variable_declaration'}:
                engine.pattern_binder.declare(node, self.env, self)
            elif node.type == 'export_statement':
                for child in node.named_children:
                    if child.type in {'lexical_declaration', 'variable_declaration'}:
                        engine.pattern_binder.declare(child, self.env, self)
                        for decl in child.named_children:
                            name = node_source_text(child_node_by_field_name(decl, 'name'))
                            self.exports[name] = self.env.get(name, UNKNOWN)
                    elif child.type == 'identifier' and 'default' in node_source_text(node):
                        self.default = self.env.get(node_source_text(child), UNKNOWN)
                    elif child.type in {'arrow_function', 'function_expression'}:
                        self.default = EvaluatedJsFunction(child, self.env, self)
        if self.default is None:
            self.default = self.env.get('App')
        if self.default is None:
            for call in walk(self.root):
                if call.type == 'call_expression' and node_source_text(child_node_by_field_name(call, 'function')).endswith('.render'):
                    args = child_node_by_field_name(call, 'arguments')
                    for jsx in walk(args):
                        opening = child_node_by_field_name(jsx, 'open_tag') or jsx
                        name = node_source_text(child_node_by_field_name(opening, 'name')) if jsx.type.startswith('jsx_') else ''
                        if isinstance(self.env.get(name), EvaluatedJsFunction):
                            self.default = self.env[name]
                            break

    def imports(self, node):
        source = child_node_by_field_name(node, 'source')
        name = self.engine.expression_evaluator.evaluate(source, self.env, self)
        if not isinstance(name, str):
            return
        target = self.engine.module_loader.resolve(self.path, name)
        clause = next((c for c in node.named_children if c.type == 'import_clause'), None)
        if not clause:
            return
        for child in clause.named_children:
            if child.type == 'identifier':
                local, imported = node_source_text(child), 'default'
                self.bind_import(local, imported, target, name)
            elif child.type == 'named_imports':
                for spec in child.named_children:
                    original = node_source_text(child_node_by_field_name(spec, 'name'))
                    local = node_source_text(child_node_by_field_name(spec, 'alias')) or original
                    self.bind_import(local, original, target, name)

    def bind_import(self, local, imported, target, package):
        if not target:
            # Only recognized framework primitives have built-in semantics.
            self.env[local] = ('builtin', imported if imported != 'default' else package)
            return
        if target.suffix == '.json':
            self.env[local] = json.loads(target.read_text())
            self.env.setdefault('__origins', {})[local] = str(target.relative_to(self.engine.repo))
        elif target.suffix in {'.jsx', '.tsx', '.js', '.ts'}:
            module = self.engine.module_loader.load(target)
            if module is None:
                self.engine.gap(self.path, self.root, 'cyclic_module_import')
                self.env[local] = UNKNOWN
            else:
                self.env[local] = module.default if imported == 'default' else module.exports.get(imported, UNKNOWN)
        else:
            self.env[local] = '/' + str(target.relative_to(self.engine.repo))
