"""Framework route adapters: public URL pattern -> entry template, per stack, grouped by framework family.

Each adapter is a deterministic function `files -> URL rows`, registered by framework fingerprint name in
ROUTE_ADAPTERS_BY_FRAMEWORK (framework_route_adapter_factory.py). Covered: Next (app + pages, basePath), Nuxt, SvelteKit,
Astro, Remix / React Router 7, Gatsby, Docusaurus / VitePress, Eleventy / Jekyll / Hugo, Shopify, WordPress classic
and block themes, Ghost, Django, Flask / FastAPI, Laravel, Rails, Express, ASP.NET Razor Pages, static HTML and
code-declared SPA routers (React Router, Vue Router, Angular, Solid / Preact) including nested `children`.
Importers use the specific module; nothing is re-exported here.

    framework_route_adapter_factory.py    ROUTE_ADAPTERS_BY_FRAMEWORK (RouteAdapterRegistration per framework),
                                          FrameworkRouteAdapterFactory, adapter_routes
                                          (monorepo dispatch + de-duplication), FrameworkRouteAdapters (the tool)
    route_rows_and_file_routing.py        route_row_record(), placeholders, substitute(), file_routes() (the generic
                                          file-system router), framework_marker_root_directories()
    source_bracket_matching.py            index_after_matching_bracket / blank_nested_bracket_contents: cut one object, call or array out of source text
    page_front_matter.py                  parse_front_matter(): YAML / TOML / JSON front matter as a flat dict
    file_system_router_adapters.py        Next, Nuxt, SvelteKit, Astro, Remix
    static_site_generator_adapters.py     Gatsby, Docusaurus / VitePress docs, Jekyll, Hugo, Eleventy, static HTML
    cms_theme_adapters.py                 Shopify, WordPress (WORDPRESS_TEMPLATE_RULES_IN_PRIORITY_ORDER), Ghost
    server_framework_adapters.py          Django, Flask / FastAPI, Laravel, Rails, Express, Razor Pages
    route_constant_resolution.py          `path: P.ABOUT` / `${BASE}/x` -> literal paths from module constants
    declared_spa_router_adapters.py       React Router / Vue Router / Angular / Solid route tables and <Route> JSX (SpaRouterFileReader)
    router_less_spa_route_seeds.py        `location.pathname` switches and nav-link arrays (SPAs with no router)
    dynamic_route_instances.py            static_params, content_instances, data_link_instances: concrete dynamic URLs
"""
