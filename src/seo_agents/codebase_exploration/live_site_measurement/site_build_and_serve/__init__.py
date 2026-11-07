"""Site build and serve (stage B): get a served copy of the target site to measure, or say why there is none.

SiteBuilderAndServer.serve() asks SiteServingStrategyFactory for the serving strategies in preference order
(deployed site_url, pre-built static HTML, install + build + preview, source-only) and returns the first ServedSite.
Building runs repository code, so every command gets a credential-free environment and its own process group.

Files in reading order:
    site_builder_and_server.py          SiteBuilderAndServer tool: serve() = build_and_serve(), install()
    site_serving_request.py             SiteServingRequest: inputs, shared log, candidate output dirs, prebuilt mode
    site_serving_strategy_factory.py    SiteServingStrategyFactory: the strategies in the order they are tried
    site_serving_strategies.py          DeployedSiteUrl / ServerRuntimeSourceOnly / PrebuiltStaticFiles /
                                        BuildDisabledSourceOnly / InstallBuildAndPreview strategies
    served_site.py                      ServedSite: what is being measured (mode, base_url, log); close() stops servers
    static_site_file_server.py          CleanURLHandler + serve_directory(): static hosting semantics
    built_html_root_detection.py        html_root(), is_unbuilt_source_shell(), spa_rewrite_configured():
                                        which built directory to serve
    dependency_installation.py          install_dependencies() once per install dir per process (InstalledDependencyDirectories)
    package_managers.py                 PackageManagerFactory (npm / pnpm / yarn / bun), workspace root, packageManager
    preview_server.py                   preview_command() per tool (PREVIEW_SERVER_FLAG_RULES_IN_PRIORITY_ORDER), start_preview(): run and wait for 2xx/3xx
    source_location_instrumentation.py  SEO_INSTRUMENT=1: temporary Vite wrapper config stamping data-seo-src
    repository_process_runner.py        run_in_process_group(), stop_process_group(), wait_for(), free_port()
    credential_free_environment.py      safe_env() allowlist, SEO_BUILD_USER identity, hand_over()
"""
