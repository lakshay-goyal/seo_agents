"""Route declaration parsers: one module per router syntax that a regex alone cannot read.

signal_profile_route_discovery.py maps a profile rule's `parser` key to one of these (DECLARED_ROUTE_PARSERS) and
runs the discovery phases. Importers use the specific module; nothing is re-exported here. Reading order:

    route_path_joining.py            join_route(): child path onto parent path (shared by the parsers below)
    jsx_route_parser.py              parse_jsx_routes(): nested <Route path> JSX trees
    route_object_tree_parser.py      RouteObjectTreeParser: `{ path, children: [...] }` route objects at any depth
    django_include_graph_parser.py   django_route_spans_by_file(): urls.py spans with include() prefixes
    rails_route_dsl_parser.py        rails_route_spans(): routes.rb DSL (RAILS_ROUTE_LINE_RULES_IN_PRIORITY_ORDER)
    next_config_parser.py            next_config(): basePath and i18n locales from next.config.*
"""
