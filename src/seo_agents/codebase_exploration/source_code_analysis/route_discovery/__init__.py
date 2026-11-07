"""Route discovery: every public URL pattern and the template that renders it.

    framework_route_adapters/          per-stack route adapters grouped by framework family (file-system routers,
                                       static site generators, CMS themes, server frameworks, SPA routers);
                                       start at framework_route_adapter_factory.py (ROUTE_ADAPTERS_BY_FRAMEWORK,
                                       FrameworkRouteAdapterFactory, FrameworkRouteAdapters)
    signal_profile_route_discovery.py  RouteDiscoveryTool: framework-agnostic routes from the 'routes' profile
                                       (convention / declaration / next.config phases, DECLARED_ROUTE_PARSERS)
    route_declaration_parsers/         one structural parser per router syntax: <Route> JSX, route-object trees,
                                       Django include() graph, Rails routes.rb DSL, next.config basePath / locales
"""
