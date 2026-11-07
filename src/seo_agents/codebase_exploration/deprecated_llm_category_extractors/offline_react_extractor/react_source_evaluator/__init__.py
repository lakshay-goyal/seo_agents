"""DEPRECATED, opt-in: bounded, allowlisted interpretation of React syntax; no JavaScript execution.

Tree-sitter builds the syntax tree. Only literal data, pure transformations, component composition and local
public-file fetches are interpreted. Browser and network side effects are never executed. Unsupported values
become coverage gaps. Used only by static_inventory.py and static_route_discovery.py (offline mode='static'). Files in reading order:
    tree_sitter_node_access.py         node_source_text(), child_node_by_field_name(), walk(): tree-sitter node access
    evaluated_values.py                UNKNOWN, EvaluatedJsFunction, EvaluatedJsxElement, EvaluatedStateSetter,
                                       EvaluatedFetchResponse, EvaluatedJsPromise: what evaluation returns
    source_module.py                   SourceModule: one parsed source file (environment, exports, default component)
    source_module_loader.py            SourceModuleLoader: resolve relative / `@/` imports, load each SourceModule once
    react_source_evaluation_engine.py  ReactSourceEvaluationEngine: shared evaluation state + the collaborators below
    pattern_binder.py                  PatternBinder: destructuring patterns and variable declarations (useState modelled)
    function_invoker.py                FunctionInvoker: run an EvaluatedJsFunction / component body (depth budget)
    expression_evaluator.py            ExpressionEvaluator: one expression node -> value (EVALUATORS_BY_NODE_TYPE, budget)
    call_expression_evaluator.py       CallExpressionEvaluator: allowlisted call steps in order, local fetch, list/string methods, setters
    jsx_element_evaluator.py           JsxElementEvaluator: JSX element -> EvaluatedJsxElement, component composition, router primitives
    composed_tree_inventory.py         project_composed_tree_to_inventory(), visible_element_text(), flatten(): element tree -> page inventory
    react_app_discovery.py             discover_app(): mount entry, static URLs and route patterns
    application_pages.py               application_pages(): one composed inventory per URL (+ interaction states)
"""
