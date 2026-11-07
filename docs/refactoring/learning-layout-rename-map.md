# Rename map: old layout -> pipeline-aligned layout (2026-11-06)

Every module that moved, and the main classes / functions that were renamed. Use it to read the historical docs
in this folder and the ADRs 0001-0003. Behaviour did not change: the output in `seo_reports/` is identical (check
`name` keys, JSON keys, file names, env vars and CLI flags are unchanged). See [ADR 0004](../decisions/0004-pipeline-aligned-layout.md).

## Packages

| Old | New |
| --- | --- |
| `orchestrator.py` | `seo_pipeline/ (orchestrator, state, stage workflow factory)` |
| `sandbox/` | `docker_sandbox/ + report_publishing/` |
| `repo_analysis/` | `codebase_exploration/` |
| `repo_analysis/agents/ (17 deterministic agents)` | `codebase_exploration/seo_signal_collectors/{site_inventory,on_page_seo,technical_seo,off_page_seo}_signals/` |
| `repo_analysis/agents/gap_workers/` | `codebase_exploration/llm_gap_resolution/` |
| `repo_analysis/agents/legacy_llm_extractors/, evidence/` | `codebase_exploration/deprecated_llm_category_extractors/` |
| `repo_analysis/tools/` | `codebase_exploration/source_code_analysis/` |
| `repo_analysis/measurement/` | `codebase_exploration/live_site_measurement/` |
| `repo_analysis/output/, repo_context/` | `codebase_exploration/exploration_report_writers/` |
| `site_reports/` | `exploration_report_reader/` |
| `keyword_research/{evidence,generation,judge,mapping,output}/` | `keyword_research/{keyword_data_collection,keyword_candidate_generation,keyword_evaluation,keyword_page_assignment,keyword_report_output}/` |
| `onpage/` | `seo_optimization/` |
| `onpage/checks/{on_page,technical}/` | `seo_optimization/{on_page_seo_checks,technical_seo_checks}/ (+ quality_assurance_checks/)` |
| `onpage/{changes,writer,validation,structured_data,content_studio,output}/` | `seo_optimization/{change_proposals,llm_content_writer,content_validation,json_ld_structured_data,new_article_generation,optimization_report_output}/` |
| `infrastructure/{llm,seo_providers,typesafe}/` | `external_service_clients/{openrouter_llm,keyword_data_apis,typesafe_jev}/` |
| `config/, errors/, verification/, runtime/` | `shared/{config,errors,precondition_verifiers,workflow_support}/` |

CLI modules: `python -m seo_agents.repo_analysis` -> `python -m seo_agents.codebase_exploration`,
`python -m seo_agents.onpage` -> `python -m seo_agents.seo_optimization`. The `seo-agents` command is unchanged.

## Classes and functions

| Old | New |
| --- | --- |
| `ADAPTERS` | `ROUTE_ADAPTERS_BY_FRAMEWORK + route_adapter_for()` |
| `ArticleStudio` | `ArticleGenerationPipeline` |
| `Attributor` | `ServedValueAttributor` |
| `AutocompleteQuestions` | `GoogleAutocompleteQuestionsClient` |
| `CategoryExtractorAgent` | `LlmCategoryExtractor` |
| `checklist.py` | `seo_check_factory.py` |
| `CHECKS (tuple)` | `SeoCheckFactory().create_all_in_run_order()` |
| `ClientDiagnosticsAgent` | `ClientRenderingHazardsCollector` |
| `CodeExplorationAgent` | `ProjectProfileCollector` |
| `CommandResult aliases LocalResult / DockerResult` | `CommandResult` |
| `create_sandbox` | `CommandRunnerFactory().create('docker')` |
| `DETERMINISTIC_AGENTS` | `SeoSignalCollectorFactory` |
| `DockerSandbox` | `DockerContainerCommandRunner` |
| `Engine` (react_source_evaluator, one 406-line class) | `ReactSourceEvaluationEngine` (shared state) composing `SourceModuleLoader`, `PatternBinder`, `FunctionInvoker`, `ExpressionEvaluator`, `CallExpressionEvaluator`, `JsxElementEvaluator` |
| `ExplorationWriter.Builder / .Evidence` | `ExplorationShardBuilder / EditEvidenceSnippets` |
| `explore_codebase` | `run_seo_signal_collectors` |
| `GapWorkerAgent` | `LlmGapResolver` |
| `GoogleAdsClient` | `GoogleAdsKeywordPlannerClient` |
| `GoogleTrendsProvider` | `GoogleTrendsClient` |
| `HeadRecipeTool` | `FrameworkHeadTagRecipeTool` |
| `improve_onpage_and_technical_seo` | `propose_onpage_and_technical_seo_changes` |
| `JevClient` | `JevDecisionModelClient` |
| `KeywordExtractionAgent` | `SourceKeywordCandidatesCollector` |
| `KeywordMapper` | `KeywordToPageAssigner` |
| `KeywordOutputWriter` | `KeywordReportWriter` |
| `KeywordPlanCheck` | `KeywordPlacementCheck` |
| `KeywordResearchWorkflow default_toolkit/generator/judge` | `KeywordResearchComponentFactory` |
| `KeywordWriter` | `KeywordSkillWriter` |
| `LegacyExtractionWorkflow` | `LlmCategoryExtractionWorkflow` |
| `LocalRunner` | `LocalShellCommandRunner` |
| `MediaLinksCheck` | `ImageAltAndInternalLinksCheck` |
| `Module` (react_source_evaluator/source_module.py) | `SourceModule` |
| `OnpageAnalysisWorkflow` | `SeoOptimizationWorkflow` |
| `OnpageCheck` | `BaseSeoCheck` |
| `OnpageOutputWriter` | `OnpageReportWriter` |
| `OnpagePrPublisher` | `OnpageReportsGitPublisher` |
| `OnpageState` | `SeoOptimizationState` |
| `orchestrator step functions` | `SeoPipelineOrchestrator methods` |
| `PageLatencyCheck` | `PageLatencyBaseline` |
| `PagePreviewRenderer` | `ExpectedPagePreviewRenderer` |
| `PageSelector` | `PageBriefSelector` |
| `parse_script(...)` (element_index/jsx_tsx_parser.py, closures `visit` / `loop_of` / `attr_value`) | `JsxTsxParser().parse(...)` + `JsxElementVisitor` (jsx_element_visitor.py) + `JsxNodeReader` (jsx_node_reader.py) |
| `PerformanceAssetsAgent` | `PerformanceAssetsCollector` |
| `PipelineState` | `SeoPipelineState` |
| `ProviderResearchToolkit` | `KeywordDataAggregator` |
| `PullRequestPublisher` | `GitHubPullRequestPublisher` |
| `repo_analysis.explore_codebase()` | `codebase_exploration_workflow.run_seo_signal_collectors()` |
| `RepoAnalysisAgent` | `BaseSeoSignalCollector` |
| `RepoAnalysisState` | `CodebaseExplorationState` |
| `RepoAnalysisWorkflow` | `CodebaseExplorationWorkflow` |
| `RepoContextBuilder` | `RepoContextWriter` |
| `Reports` | `ExplorationReports` |
| `RepositoryCloner` | `GitRepositoryCloner` |
| `repository_tools(snapshot, ...)` (one function of closures) | `RepositoryToolset(snapshot, ...).as_langchain_tools()` (state on `self`, one method per tool) |
| `RouteDiscoveryAgent` | `RouteCollector` |
| `run_legacy_extraction` | `run_llm_category_extraction` |
| `run_legacy_llm_extractors` | `run_deprecated_llm_category_extractors` |
| `run_onpage` | `run_seo_optimization` |
| `SandboxPipeline` | `HostSideSandboxRunner` |
| `SearchConsoleClient` | `GoogleSearchConsoleClient` |
| `SiteLevelBuilder` | `SiteWideChangeBuilder` |
| `SiteServer` | `SiteBuilderAndServer` |
| `SkillWriter` | `ValidatedSkillWriter` |
| `TechnicalOnpageCheck` | `PageTechnicalBasicsCheck` |
| `records` (closure inside `validate_observations`, deprecated) | `require_observation_records` (module function in `category_report_verification.py`) |

## Ordered rule chains (if/elif -> `*_RULES_IN_PRIORITY_ORDER`)

Each long if/elif rule chain became an ordered tuple of small rule objects (`name`, `matches`, `result` / `apply`),
read by `shared/workflow_support/ordered_rule_chain.first_matching_rule()` (Chain of Responsibility). Same order, the
first match wins, the old `else` stays at the call site. Function names are unchanged.

| Function (module) | Rule tuple (rule class) | Rules |
| --- | --- | ---: |
| `preview_command` (`live_site_measurement/site_build_and_serve/preview_server.py`) | `PREVIEW_SERVER_FLAG_RULES_IN_PRIORITY_ORDER` (`PreviewServerFlagRule`) | 6 |
| `annotate_scope` (`site_model/site_model_assembly/edit_scope_annotation.py`) | `EDIT_SCOPE_RULES_IN_PRIORITY_ORDER` (`EditScopeRule`) | 4 |
| `wordpress_routes` (`framework_route_adapters/cms_theme_adapters.py`) | `WORDPRESS_TEMPLATE_RULES_IN_PRIORITY_ORDER` (`WordPressTemplateRule`) | 10 |
| `catch_all_rewrites` (`site_model/url_manifest.py`) | `CATCH_ALL_REWRITE_RULES_IN_PRIORITY_ORDER` (`CatchAllRewriteRule`) | 5 |
| `_config_mode` (`technical_seo_signals/rendering_strategy_collector.py`) | `FRAMEWORK_CONFIG_RENDERING_RULES_IN_PRIORITY_ORDER` (`FrameworkConfigRenderingRule`) | 7 |
| `comment_ranges` (`signal_profiles/signal_profile_runner.py`) | `COMMENT_SYNTAX_RULES_IN_PRIORITY_ORDER` (`CommentSyntaxRule`) | 5 |
| `_RenderedHtmlSummaryParser.handle_starttag` (`live_site_measurement/rendered_html_summary.py`) | `HEAD_AND_MEDIA_TAG_RULES_IN_PRIORITY_ORDER` (`HeadAndMediaTagRule`) | 7 |
| `head_fields` (`site_model/source_lens/head_field_extraction.py`) | `HEAD_ELEMENT_RULES_IN_PRIORITY_ORDER` (`HeadElementRule`) | 5 |
| `parse_sitemap` (`source_code_analysis/page_content/robots_sitemap_parsing.py`) | `SITEMAP_ELEMENT_RULES_IN_PRIORITY_ORDER` (`SitemapElementRule`) | 4 |
| `rails_route_spans` (`route_discovery/signal_profile_route_discovery.py`) | `RAILS_ROUTE_LINE_RULES_IN_PRIORITY_ORDER` (`RailsRouteLineRule`) | 6 |
| `check_block` (`seo_optimization/content_validation/content_block_checks.py`) | `BLOCK_SHAPE_CHECK_BY_TAG` (pure tag dispatch, so a dict registry since the audit pass; was `BLOCK_SHAPE_RULES_IN_PRIORITY_ORDER`) | 4 |
| `px_width` (`seo_optimization/on_page_seo_checks/head_hygiene_check.py`) | `CHARACTER_WIDTH_RULES_IN_PRIORITY_ORDER` (`CharacterWidthRule`) | 4 |
| `_ArticleHtmlParser.handle_starttag` (`seo_optimization/new_article_generation/html_content_extractor.py`) | `START_TAG_RECORD_RULES_IN_PRIORITY_ORDER` (`StartTagRecordRule`) | 6 |
| `FunctionInvoker.invoke` (deprecated `react_source_evaluator/function_invoker.py`) | `STATEMENT_RULES_IN_PRIORITY_ORDER` (`StatementRule`) | 4 |
| `PatternBinder.bind` (deprecated `react_source_evaluator/pattern_binder.py`) | `PATTERN_RULES_IN_PRIORITY_ORDER` (`PatternRule`) | 4 |
| `JsxElementEvaluator.evaluate_element` (deprecated `react_source_evaluator/jsx_element_evaluator.py`) | `BUILTIN_COMPONENT_RULES_IN_PRIORITY_ORDER` (`BuiltinComponentRule`) | 5 |
| `validate_observations` (deprecated `category_report_verification.py`) | `CATEGORY_OBSERVATION_RULES_IN_PRIORITY_ORDER` (`CategoryObservationRule`) | 7 |
| `inventory` (deprecated `offline_react_extractor/static_inventory.py`) | `CATEGORY_INVENTORY_RULES_IN_PRIORITY_ORDER` (`CategoryInventoryRule`) | 7 |
| `RepositoryToolset.query_index` (deprecated `langchain_repository_tools/repository_toolset.py`) | `INDEX_QUERY_RULES_IN_PRIORITY_ORDER` (`IndexQueryRule`) | 5 |
| `build_source_context` (deprecated `source_context.py`) | `SOURCE_FILE_RULES_IN_PRIORITY_ORDER` (`SourceFileRule`) | 6 |

## Character / token scanners (state-machine loops -> scanner classes)

Each hand-written scanning loop became a small class whose methods are the named steps of the old loop. They move a
shared `SourceTextCursor` (`source_code_analysis/source_text_scanning/source_text_cursor.py`: position, `current`,
`advance`, `skip_string_literal`, `skip_line_comment`, `skip_block_comment`). Indices, output strings and exceptions are
unchanged (old and new run side by side on the test suite, the 19 fixture sites and generated edge cases: 0 differences).
Paths are relative to `codebase_exploration/`.

| Old (module) | New class (module) | Entry point now |
| --- | --- | --- |
| `js_object_to_json` (`seo_signal_collectors/on_page_seo_signals/structured_data_collector.py`) | `JsObjectLiteralToJsonConverter` (`source_code_analysis/source_text_scanning/js_object_literal_to_json_converter.py`) | `JsObjectLiteralToJsonConverter(source).convert()` |
| loop inside `balanced_literal_text` (same module) | `BalancedBracketScanner` (`source_text_scanning/balanced_bracket_scanner.py`) | `balanced_literal_text` kept (3 callers) |
| loop inside `index_after_matching_bracket` (`framework_route_adapters/source_bracket_matching.py`) | `BalancedBracketScanner(..., skips_comments=True)` | `index_after_matching_bracket` kept (15 callers) |
| loop inside `tag_end` (`site_model/source_lens/edit_insertion_points.py`) | `StartTagEndScanner(..., backslash_escapes=False, brace_depth_floor_at_zero=False)` (`source_text_scanning/start_tag_end_scanner.py`) | `tag_end` kept (line/col conversion) |
| `_tag_end` (`route_discovery/signal_profile_route_discovery.py`) | `StartTagEndScanner(..., backslash_escapes=True, brace_depth_floor_at_zero=True)` | called from `parse_jsx_routes` |
| loop inside `SourceIndex.block_end` (`repository_snapshot/source_index.py`); `OPENERS, CLOSERS` | `BracketBlockEndScanner` (`source_text_scanning/bracket_block_end_scanner.py`); `OPENING_BRACKETS, CLOSING_BRACKETS` | `SourceIndex.block_end` kept |
| `mask_braces` (`source_parsing/element_index/template_directive_masking.py`) | `TemplateBraceMasker` (same module) | `TemplateBraceMasker(text, start).mask()` |
| `parse_object_routes` (`route_discovery/signal_profile_route_discovery.py`) | `RouteObjectTreeParser` (same module) | `RouteObjectTreeParser(text).route_spans()` |
| `MarkupIndexer._scan_directives`, `MarkupIndexer.loops` / `.blocks`; `LOOP_OPEN`, `LOOP_CLOSE`, `GO_BLOCK_*`, `ERB_BLOCK_*` (`markup_indexer.py`) | `TemplateLoopDirectiveTracker` (`source_parsing/element_index/template_loop_directive_tracker.py`, constants moved with it) | `MarkupIndexer.loop_directives.scan(text)` / `.innermost_loop()` |
| `literal_markup` (deprecated `offline_react_extractor/static_inventory.py`) | `JsxLiteralMarkupBuilder` (deprecated `offline_react_extractor/jsx_literal_markup_builder.py`) | `JsxLiteralMarkupBuilder(text).build()` |

## Process-wide state (module globals -> one named class + one process-wide instance)

Same lifetime, same locks, same atexit hook; the default instance is used unless a caller passes another one.

| Old module global (module) | New class / process-wide instance | Injectable through |
| --- | --- | --- |
| `_POOL`, `_POOL_LOCK`, `_pool()`, `close_browsers()` (`live_site_measurement/page_renderer.py`) | `ChromiumRenderThreadPool` (`started_job_queue()`, `close()`) / `PROCESS_CHROMIUM_RENDER_POOL` (atexit `close(5)`) | `PageRenderer(render_pool=...)`, `render_pool=` on `measure_url` / `render_url` / `render_devices` |
| `_PARSERS`, `tree_sitter_parser()` (`source_parsing/element_index/tree_sitter_parser_cache.py`) | `TreeSitterParserCache` (`parser_for(language)`) / `PROCESS_TREE_SITTER_PARSER_CACHE` | - (callers are functions) |
| `INSTALLED_DIRS` (`live_site_measurement/site_build_and_serve/dependency_installation.py`) | `InstalledDependencyDirectories` (`contains`, `remember`) / `PROCESS_INSTALLED_DEPENDENCY_DIRECTORIES` | `install_dependencies(..., installed_directories=...)` |
| `_AUTH_FAILED`, `_AUTH_REASON`, `reset_auth_failure()` (`llm_gap_resolution/gap_task_solver.py`) | `ProviderAuthFailureLatch` (`is_tripped`, `trip`, `reset`) / `PROCESS_PROVIDER_AUTH_FAILURE_LATCH` (`llm_gap_resolution/provider_auth_failure_latch.py`) | `solve(..., auth_failure_latch=...)`, `solve_uncached(..., auth_failure_latch=...)` |

## Shared helpers (same name, different behaviour -> one precise name each)

Every look-alike helper was compared exactly. Only two pairs were identical, and both were merged into the lower
layer (`codebase_exploration/source_code_analysis`, which `live_site_measurement` may import): `rendered_html_summary`
now imports `SEMANTIC_SECTION_TAGS` (from `element_record_building_blocks.py`) and `VOID_HTML_TAGS` (from `markup_indexer.py`)
instead of keeping copies. No group was identical across stages, so no new `shared/` module was needed. All other
look-alikes behave differently on real inputs (example input in brackets), so each one is renamed to state what it does:

| Module | Old | New | Differs by |
| --- | --- | --- | --- |
| `exploration_report_reader/site_page_status_map.py` | `page_noindex(page)` | `page_record_has_noindex` | reads a site-model page record, returns bool |
| `seo_optimization/technical_seo_checks/indexability_check.py` | `page_noindex(ctx)` | `meta_and_header_robots_directives_with_noindex` | returns (meta, header, noindex) |
| `exploration_report_reader/canonical_origin.py` | `LOCAL_HOST` | `LOOPBACK_RANGE_OR_LOCAL_DOMAIN_HOSTNAME` | any 127.x.x.x, `*.localhost` (`127.0.0.2` matches) |
| `seo_optimization/technical_seo_checks/page_technical_basics_check.py` | `LOCAL_HOST` | `LOOPBACK_ADDRESS_OR_DOT_LOCAL_HOSTNAME` | only 127.0.0.1 (`127.0.0.2` does not) |
| `exploration_report_reader/site_page_status_map.py` | `_path_of` | `_url_without_host_fragment_or_final_slash` | keeps `?query` (`/a/b/?q=1`) |
| `exploration_report_reader/exploration_report_lookups.py` | `_url_key` | `_path_without_query_fragment_or_trailing_slash` | regex, http(s) hosts only (`/a/b`) |
| `exploration_report_reader/keyword_plan_normalizer.py` | `_site_path` | `_url_without_host_or_final_slash` | keeps query and fragment (`/a/b/?q=1#f`) |
| `seo_optimization/technical_seo_checks/indexability_check.py` | `path_of` | `urlsplit_path_without_trailing_slash_or_none` | urlsplit; None when empty/unparsable |
| `seo_optimization/technical_seo_checks/link_hygiene_check.py` | `path_of` | `path_with_query_and_fragment` | keeps the trailing slash, query and fragment |
| `codebase_exploration/site_model/value_attribution/comparable_values.py` | `path_of` | `urlsplit_path_without_trailing_slash` | urlsplit; raises on bad URLs, `''` -> `/` |
| `exploration_report_reader/page_link_records.py` | `_host_of` | `_lowercase_hostname_without_www` | drops `www.` (`x.com`) |
| `seo_optimization/technical_seo_checks/security_check.py` | `host_of` | `lowercase_hostname` | keeps `www.` (`www.x.com`) |
| `seo_optimization/technical_seo_checks/hreflang_i18n_check.py` | `norm(url)` | `hostname_and_path_key` | returns a (host, path) tuple |
| `seo_optimization/json_ld_structured_data/json_ld_vocabulary.py` | `norm(text)` | `lowercase_unicode_words_without_tags` | keeps unicode word chars (`a amp b c`) |
| `seo_optimization/content_validation/text_tokenization.py` | `normalize(text)` | `lowercase_ascii_words_without_markup` | ASCII only, strips markup (`a b c`) |
| `seo_optimization/content_validation/text_tokenization.py` | `stem(token)` | `strip_plural_s` | only a trailing `s` (keyword_research `stem` also maps `ies` -> `y`) |
| `codebase_exploration/site_model/value_attribution/comparable_values.py` | `norm(value)` | `casefolded_unescaped_text_or_empty` | `None` -> `''` |
| `codebase_exploration/site_model/site_model_assembly/edit_verification.py` | `norm(value)` | `casefolded_unescaped_text` | `None` -> `'none'` |
| `codebase_exploration/live_site_measurement/rendered_html_summary.py` | `norm(value)` | `whitespace_collapsed_string` | whitespace only, no unescape/casefold |
| `seo_optimization/on_page_seo_checks/head_hygiene_check.py` | `squash` | `whitespace_collapsed_text_or_empty` | non-string -> `''` |
| `seo_optimization/on_page_seo_checks/social_meta_check.py` | `squash` | `whitespace_collapsed_text_or_unchanged` | non-string returned as is |
| `exploration_report_reader/brand_and_site_type_detection.py` | `SOCIAL` | `SOCIAL_OR_REFERENCE_SITE_URL` | any path on a social/reference domain |
| `codebase_exploration/exploration_report_writers/exploration_shards/keyword_and_entity_shards.py` | `SOCIAL` | `SOCIAL_PROFILE_URL_SHAPE` | profile URL shapes only (`twitter.com/share` excluded) |
| `seo_optimization/json_ld_structured_data/visible_page_facts/page_text_facts.py` | `absolute` | `absolute_percent_encoded_url_or_none` | percent-encodes; None when unresolvable |
| `seo_optimization/on_page_seo_checks/social_meta_check.py` | `absolute` | `absolute_share_image_url` | keeps `data:`, no encoding |
| `seo_optimization/on_page_seo_checks/head_hygiene_check.py` | `tokens` | `content_word_set` | set of non-stopwords |
| `codebase_exploration/source_code_analysis/page_content/keyword_extraction.py` | `tokens` | `casefolded_words_longer_than_one_char` | ordered list |
| `codebase_exploration/exploration_report_writers/exploration_shards/shard_json_formatting.py` | `tokens` | `estimated_token_count` | a number: `len(text) // 4` |
| `seo_optimization/new_article_generation/html_content_extractor.py` | `VOID` | `VOID_HTML_TAGS_EXCEPT_PARAM` | no `param` |
| `codebase_exploration/deprecated_llm_category_extractors/offline_react_extractor/static_inventory.py` | `VOID` | `VOID_JSX_TAGS_WITH_SVG_IMAGE` | adds SVG `image`, no `base`/`col`/`param` |

Second pass (AST scan of every module-level function and UPPER_CASE constant in `src/seo_agents`): 103 names were
defined in two or more modules before this pass; afterwards only the entry-point names `main` and `parse_args` remain
(left on purpose). Only `TIERS` in the two skill writers was identical; every other group differs (bodies/values compared
with the AST), so each member got a name that states what it is. Class methods, tool names, JSON keys, result keys, CLI
phase names (`analyze` / `publish`) and env var names are unchanged. Tool-wrapper classes expose the renamed function
under its new name (e.g. `ContentValidators.lowercase_words_without_markup`).

| Module | Old | New | Differs by |
| --- | --- | --- | --- |
| **Merged (identical copies)** | | | |
| `keyword_research/keyword_candidate_generation/keyword_skill_writer.py` | `TIERS` | `shared/config/llm_model_settings.SKILL_STARTING_TIERS` | same `('small', 'haiku', 'mid')` in both writers -> one constant in the shared config layer |
| `seo_optimization/llm_content_writer/content_writer.py` | `TIERS` | `shared/config/llm_model_settings.SKILL_STARTING_TIERS` | see above |
| `gap_task_prompts.py`, `signal_profile_runner.py`, `keyword_skill_writer.py`, `content_writer.py` | `SKILLS_DIR` (alias) | removed: use `GAP_WORKER_PROMPTS_DIR` / `SIGNAL_PROFILE_DOCS_DIR` / `KEYWORD_RESEARCH_PROMPTS_DIR` / `ONPAGE_PROMPTS_DIR` | four aliases of four different folders |
| **Functions** | | | |
| `codebase_exploration/seo_signal_collectors/technical_seo_signals/hreflang_i18n_collector.py` | `_scalar` | `_config_value_after_key` | (text, key) -> word after `key:`/`key=` |
| `codebase_exploration/source_code_analysis/route_discovery/framework_route_adapters/page_front_matter.py` | `_scalar` | `_unquoted_scalar_or_inline_list` | unquotes a front-matter value, `[a, b]` -> list |
| `keyword_research/keyword_evaluation/accept_reject_decision.py` | `_score` | `_raw_answer_score` | raw judge score |
| `keyword_research/keyword_evaluation/composite_keyword_score.py` | `_score` | `_normalized_answer_score` | score / SCORE_LEVELS |
| `codebase_exploration/source_code_analysis/repository_snapshot/repository_snapshot.py` | `_summarise` | `_limitations_coverage_and_doc_files` | walk summary tuple |
| `external_service_clients/openrouter_llm/token_usage_tracking.py` | `_summarise` | `_rounded_usage_summary` | usage copy with rounded cost + cache hit rate |
| `codebase_exploration/site_model/source_lens/page_value_extraction.py` | `alt_status` | `source_alt_status` | missing/empty/expression/literal |
| `seo_optimization/on_page_seo_checks/image_alt_and_internal_links_check.py` | `alt_status` | `image_alt_quality_status` | adds generic/composed |
| `docker_sandbox/container_phase_entrypoint.py` | `analyze` | `run_pipeline_and_get_bundle_path` | CLI phase name `analyze` unchanged |
| `seo_optimization/new_article_generation/competitor_pattern_analyzer.py` | `analyze` | `summarize_competitor_pages` | competitor pages -> patterns + benchmarks |
| `docker_sandbox/container_phase_entrypoint.py` | `publish` | `open_reports_pull_request` | CLI phase name `publish` unchanged |
| `seo_optimization/new_article_generation/article_publisher.py` | `publish` | `copy_articles_into_app` | copies approved articles into the app blog |
| `seo_optimization/optimization_report_output/onpage_reports_git_publisher.py` | `publish` | `commit_and_push_onpage_reports` | git add/commit/push (the `OnpageReportsGitPublisher.publish` method keeps its name) |
| `codebase_exploration/source_code_analysis/route_discovery/framework_route_adapters/page_front_matter.py` | `as_list` | `as_string_list` | `''` -> `[]`, items stringified |
| `seo_optimization/json_ld_structured_data/json_ld_property_checks.py` | `as_list` | `wrap_in_list_unless_list` | `None` -> `[None]` |
| `codebase_exploration/deprecated_llm_category_extractors/offline_react_extractor/static_inventory.py` | `attributes` | `jsx_literal_attributes` | {name: str} |
| `codebase_exploration/source_code_analysis/page_content/page_inventory.py` | `attributes` | `attribute_values_with_dynamic_flag` | {name: {value, dynamic}} |
| `codebase_exploration/seo_signal_collectors/on_page_seo_signals/structured_data_collector.py` | `balanced` | `balanced_literal_text` | returns the text or None |
| `codebase_exploration/source_code_analysis/route_discovery/framework_route_adapters/source_bracket_matching.py` | `balanced` | `index_after_matching_bracket` | returns an index; comment-aware |
| `codebase_exploration/deprecated_llm_category_extractors/source_context.py` | `build_context` | `build_source_context` | DEPRECATED snapshot -> source records |
| `exploration_report_reader/page_context_builder.py` | `build_context` | `build_page_context` | one page context dict |
| `keyword_research/keyword_research_workflow.py` | `build_graph()` (module function) | `build_keyword_research_graph` | the `build_graph` methods keep their names |
| `seo_optimization/seo_optimization_workflow.py` | `build_graph()` (module function) | `build_seo_optimization_graph` | see above |
| `codebase_exploration/live_site_measurement/link_checker.py` | `check_links` | `check_link_urls_over_http` | HTTP HEAD/GET checks |
| `seo_optimization/content_validation/link_and_anchor_checks.py` | `check_links` | `check_inline_links_and_markup` | raises on unknown site paths / markup |
| `exploration_report_reader/page_field_accessors.py` | `clean` | `whitespace_collapsed_text_or_none` | non-string or empty -> None |
| `seo_optimization/new_article_generation/html_content_extractor.py` | `clean` | `whitespace_collapsed_text` | falsy -> `''` |
| `codebase_exploration/exploration_report_writers/exploration_shards/shard_json_formatting.py` | `compact` | `drop_empty_values_and_zero_counts` | recursive, drops `*_count == 0` |
| `seo_optimization/json_ld_structured_data/json_ld_node_builders.py` | `compact` | `drop_empty_properties` | one level only |
| `codebase_exploration/llm_gap_resolution/gap_task_solver.py` | `default_factory` | `create_gap_worker_chat_model` | gap-worker token cap |
| `keyword_research/keyword_candidate_generation/keyword_skill_writer.py` | `default_factory` | `create_keyword_chat_model` | SEO_KEYWORD_* env |
| `seo_optimization/llm_content_writer/content_writer.py` | `default_factory` | `create_onpage_chat_model` | SEO_ONPAGE_* / SEO_ARTICLE_* env |
| `codebase_exploration/source_code_analysis/route_discovery/signal_profile_route_discovery.py` | `django_routes` | `django_route_spans_by_file` | {file: [(start, end, route, include)]}; the adapter `django_routes(files)` keeps the `<framework>_routes` adapter name |
| `codebase_exploration/source_code_analysis/route_discovery/signal_profile_route_discovery.py` | `rails_routes` | `rails_route_spans` | (start, end, route); the adapter `rails_routes(files)` keeps its name |
| `keyword_research/keyword_data_collection/derived_keyword_metrics.py` | `domain_of` | `host_without_www_or_empty` | missing -> `''` |
| `keyword_research/keyword_text_normalization.py` | `domain_of` | `host_without_www_or_none` | missing -> None |
| `keyword_research/keyword_report_output/keyword_report_writer.py` | `dump` | `write_pretty_json_with_json_default` | json_default encoder, no mkdir |
| `seo_optimization/optimization_report_output/onpage_report_writer.py` | `dump` | `write_pretty_json_creating_parent_dirs` | mkdir parents, no encoder |
| `seo_optimization/change_proposals/site_wide_change_builder.py` | `duplicates` | `pages_sharing_plan_value` | [{value, pages}] across pages |
| `seo_optimization/on_page_seo_checks/head_hygiene_check.py` | `duplicates` | `exact_and_near_duplicates` | (exact, near) for one text |
| `external_service_clients/keyword_data_apis/cached_http_transport.py` | `env_flag` | `provider_env_flag` | off only for 0/false/no/off |
| `seo_pipeline/seo_pipeline_orchestrator.py` | `env_flag` | `strict_env_flag` | on only for 1/true/yes |
| `shared/config/environment_settings.py` | `env_flag` | `lenient_env_flag` | off only for '0', '', 'false', 'False' |
| `codebase_exploration/deprecated_llm_category_extractors/offline_react_extractor/react_source_evaluator/tree_sitter_node_access.py` | `field` | `child_node_by_field_name` | tree-sitter child |
| `codebase_exploration/site_model/source_lens/value_field_records.py` | `field` | `value_field_record` | builds a value dict |
| `codebase_exploration/source_code_analysis/page_content/page_inventory.py` | `front_matter` | `indexed_file_front_matter` | (index, path) -> dict or None |
| `codebase_exploration/source_code_analysis/route_discovery/framework_route_adapters/page_front_matter.py` | `front_matter` | `parse_front_matter` | source -> flat dict, also JSON |
| `exploration_report_reader/head_tag_recipes.py` | `head_recipe` | `head_recipe_with_local_fallback` | shared recipe, else local table |
| `shared/config/framework_head_tag_recipes.py` | `head_recipe` | `framework_head_recipe` | framework table only |
| `exploration_report_reader/head_tag_recipes.py` | `head_scope` | `measured_page_head_scope` | uses page/site measurements |
| `shared/config/framework_head_tag_recipes.py` | `head_scope` | `framework_head_scope` | framework only |
| `seo_optimization/technical_seo_checks/performance_check.py` | `header_findings` | `cache_and_server_response_findings` | Cache-Control + TTFB |
| `seo_optimization/technical_seo_checks/security_check.py` | `header_findings` | `security_header_findings` | missing security headers |
| `seo_optimization/change_proposals/expected_page_preview_renderer.py` | `inline` | `escaped_html_keeping_inline_tags` | stays HTML |
| `seo_optimization/new_article_generation/article_renderer.py` | `inline` | `inline_html_to_markdown_with_citations` | HTML -> Markdown |
| `keyword_research/keyword_data_collection/provider_response_readers.py` | `intent_of` | `intent_from_label` | label -> Intent |
| `seo_optimization/seo_check_framework/prior_check_result_readers.py` | `intent_of` | `intent_check_data` | prior results -> intent data |
| `codebase_exploration/site_model/site_model_assembly/edit_scope_annotation.py` | `is_shell_file` | `renders_on_every_route` | uses page composition |
| `exploration_report_reader/head_tag_recipes.py` | `is_shell_file` | `matches_shell_file_pattern` | path regex only |
| `keyword_research/keyword_text_normalization.py` | `jaccard` | `set_jaccard` | two sets |
| `seo_optimization/on_page_seo_checks/head_hygiene_check.py` | `jaccard` | `content_word_jaccard` | two texts |
| `seo_optimization/change_proposals/expected_page_preview_renderer.py` | `json_ld` | `json_ld_script_tag` | data -> <script> |
| `seo_optimization/new_article_generation/article_renderer.py` | `json_ld` | `article_json_ld_graph` | article -> @graph |
| `codebase_exploration/site_model/site_model_assembly/link_graph.py` | `link_graph` | `annotate_inbound_links_and_orphans` | writes in_count/orphan on every page |
| `exploration_report_reader/page_link_records.py` | `link_graph` | `page_link_graph_fields` | reads one page |
| `codebase_exploration/site_model/source_lens/page_value_extraction.py` | `link_kind` | `classify_href_with_resources` | adds `resource` (`/a.pdf`) |
| `codebase_exploration/site_model/value_attribution/link_attributor.py` | `link_kind` | `classify_href_by_own_hosts` | only http(s) is absolute |
| `codebase_exploration/source_code_analysis/page_content/page_inventory.py` | `link_kind` | `classify_href_without_hosts` | non-string -> `dynamic` |
| `codebase_exploration/exploration_report_writers/exploration_writer.py` | `load_exploration` | `load_exploration_planner_view` | keys are file names, optional shards |
| `exploration_report_reader/exploration_reports_loader.py` | `load_exploration` | `load_exploration_site_shards` | eight fixed shards |
| `codebase_exploration/llm_gap_resolution/gap_task_prompts.py` | `load_skill` | `load_gap_task_skill` | per-family examples |
| `keyword_research/keyword_candidate_generation/keyword_skill_writer.py` | `load_skill` | `load_keyword_skill_prompt` | K principles (the `load_skill` method keeps its name) |
| `seo_optimization/llm_content_writer/content_writer.py` | `load_skill` | `load_onpage_skill_prompt` | P principles + article limits |
| `keyword_research/keyword_research_nodes/utc_timestamp.py` | `now` | `utc_timestamp_iso` | ISO UTC |
| `shared/workflow_support/step_logger.py` | `now` | `local_clock_time` | HH:MM:SS |
| `seo_optimization/on_page_seo_checks/content_quality_check.py` | `number` | `number_or_zero` | int/float else 0 |
| `seo_optimization/technical_seo_checks/performance_check.py` | `number` | `float_or_zero` | parses `'12'` -> 12.0 |
| `keyword_research/keyword_data_collection/derived_keyword_metrics.py` | `page_type_guess` | `serp_page_type_guess` | URL + title, forum/tool |
| `keyword_research/page_brief_selector.py` | `page_type_guess` | `site_page_type_from_path` | path only, listing/contact/about |
| `codebase_exploration/source_code_analysis/page_content/robots_sitemap_parsing.py` | `parse_robots` | `parse_robots_groups_and_sitemaps` | groups + sitemaps |
| `seo_optimization/technical_seo_checks/crawlability_check.py` | `parse_robots` | `parse_robots_with_diagnostics` | adds unknown/malformed/crawl delays |
| `codebase_exploration/deprecated_llm_category_extractors/offline_react_extractor/react_source_evaluator/composed_tree_inventory.py` | `plain` | `visible_element_text` | element tree |
| `codebase_exploration/source_code_analysis/page_content/page_inventory.py` | `plain` | `markup_fragment_text` | markup string |
| `keyword_research/keyword_candidate_generation/keyword_skill_writer.py` | `principle_sections` | `keyword_principle_sections` | K sections |
| `seo_optimization/llm_content_writer/content_writer.py` | `principle_sections` | `onpage_principle_sections` | P sections |
| `codebase_exploration/exploration_report_writers/repo_context_writer.py` | `prune` | `drop_empty_values_recursively` | keeps False/0 |
| `seo_optimization/json_ld_structured_data/json_ld_validation_rules.py` | `prune` | `prune_invalid_nodes` | drops invalid @graph nodes |
| `seo_optimization/technical_seo_checks/indexability_check.py` | `redirect_findings` | `page_redirect_findings` | loops, chains, final URL |
| `seo_optimization/technical_seo_checks/page_technical_basics_check.py` | `redirect_findings` | `temporary_redirect_findings` | 302/307 -> permanent |
| `keyword_research/keyword_candidate_generation/keyword_skill_writer.py` | `render_limits` | `render_keyword_limit_placeholders` | one number per name |
| `seo_optimization/content_validation/content_policy.py` | `render_limits` | `render_content_limit_placeholders` | `low-high`, `.min`, `.max` |
| `codebase_exploration/deprecated_llm_category_extractors/offline_react_extractor/static_inventory.py` | `resolve_import` | `resolve_import_to_file_path` | disk paths, `@/` alias |
| `codebase_exploration/deprecated_llm_category_extractors/source_context.py` | `resolve_import` | `resolve_relative_import_in_snapshot` | snapshot keys; tool name `resolve_import` unchanged |
| `codebase_exploration/seo_signal_collectors/technical_seo_signals/sitemap_robots_collector.py` | `robots_directives` | `robots_directive_records` | records from source signals (result key `robots_directives` unchanged) |
| `seo_optimization/technical_seo_checks/indexability_check.py` | `robots_directives` | `parse_robots_directives_for_agent` | text -> {directive: value} |
| `seo_optimization/technical_seo_checks/crawlability_check.py` | `robots_findings` | `robots_txt_policy_findings` | robots.txt |
| `seo_optimization/technical_seo_checks/indexability_check.py` | `robots_findings` | `robots_meta_and_header_findings` | meta robots / X-Robots-Tag |
| `codebase_exploration/live_site_measurement/http_probe.py` | `site_origin` | `scheme_host_and_port` | tuple |
| `exploration_report_reader/exploration_report_lookups.py` | `site_origin` | `measured_site_origin` | origin string (the `ExplorationReportsLoader.site_origin` method keeps its name) |
| `keyword_research/keyword_candidate_generation/keyword_skill_writer.py` | `skill_ladder` | `keyword_skill_tier_ladder` | SEO_KEYWORD_TIER (the `skill_ladder` method keeps its name) |
| `seo_optimization/llm_content_writer/content_writer.py` | `skill_ladder` | `onpage_skill_tier_ladder` | SEO_ONPAGE_TIER, local fallback |
| `keyword_research/keyword_data_collection/derived_keyword_metrics.py` | `stem` | `strip_inflection_suffix` | -ing/-ed/-ly/-es too |
| `keyword_research/keyword_text_normalization.py` | `stem` | `singular_form` | -ies -> -y, -s only |
| `keyword_research/keyword_data_collection/derived_keyword_metrics.py` | `tokens` | `lowercase_alphanumeric_tokens` | ordered list, keeps stopwords |
| `keyword_research/keyword_text_normalization.py` | `tokens` | `stemmed_content_token_set` | set, stopwords removed |
| `codebase_exploration/exploration_report_writers/report_schema_validation.py` | `validate` | `json_schema_errors` | list of 'path: message' |
| `codebase_exploration/llm_gap_resolution/gap_answer_validation.py` | `validate` | `validate_gap_answer` | raises, returns the answer |
| `seo_optimization/json_ld_structured_data/json_ld_validation_rules.py` | `validate` | `json_ld_issues` | issue rows |
| `exploration_report_reader/page_field_accessors.py` | `videos` | `page_video_rows` | exploration rows |
| `seo_optimization/json_ld_structured_data/visible_page_facts/image_and_video_facts.py` | `videos` | `video_objects_on_page` | VideoObject facts |
| `keyword_research/keyword_candidate_generation/keyword_text_checks.py` | `word_count` | `keyword_word_count` | returns a number |
| `seo_optimization/content_validation/answer_shape_checks.py` | `word_count` | `check_word_count_in_range` | raises |
| `codebase_exploration/live_site_measurement/rendered_html_summary.py` | `words` | `unicode_word_count` | a number |
| `codebase_exploration/llm_gap_resolution/gap_answer_validation.py` | `words` | `casefolded_word_tokens` | token list |
| `seo_optimization/content_validation/text_tokenization.py` | `words` | `lowercase_words_without_markup` | token list, markup stripped |

Constants (old name -> new name per module; all values differ within a group):

| Old | Module -> new name |
| --- | --- |
| `AGGREGATORS` | `keyword_data_collection/derived_keyword_metrics.py` -> `REVIEW_AND_MARKETPLACE_AGGREGATOR_DOMAINS`; `new_article_generation/serp_source.py` -> `PLATFORM_AND_COMMUNITY_DOMAINS` |
| `ATTR` | `static_inventory.py (DEPRECATED)` -> `JSX_LITERAL_ATTRIBUTE`; `page_inventory.py` -> `QUOTED_OR_BRACED_ATTRIBUTE`; `markup_indexer.py` -> `HTML_ATTRIBUTE_WITH_OPTIONAL_VALUE` |
| `BASE_URL` | `dataforseo_client.py` -> `DATAFORSEO_API_BASE_URL`; `google_ads_keyword_planner_client.py` -> `GOOGLE_ADS_API_BASE_URL`; `google_search_console_client.py` -> `SEARCH_CONSOLE_SITES_API_BASE_URL` |
| `BLOCK_TAGS` | `rendered_html_summary.py` -> `TEXT_BLOCK_TAGS_WITH_PRE`; `page_value_extraction.py` -> `TEXT_BLOCK_TAGS_WITHOUT_PRE`; `content_block_checks.py` -> `STRUCTURED_CONTENT_BLOCK_TAGS` |
| `CHECK` | `crawlability_check.py` -> `CRAWLABILITY_CHECK_NAME`; `hreflang_i18n_check.py` -> `HREFLANG_I18N_CHECK_NAME`; `indexability_check.py` -> `INDEXABILITY_CHECK_NAME`; `performance_check.py` -> `PERFORMANCE_CHECK_NAME`; `security_check.py` -> `SECURITY_CHECK_NAME` |
| `CHROME` | `rendered_html_summary.py` -> `LAYOUT_CHROME_TAGS`; `html_content_extractor.py` -> `LAYOUT_CHROME_AND_FORM_TAGS` |
| `DATA_KINDS` | `edit_scope_annotation.py` -> `DATA_FILE_EDIT_KINDS`; `heading_and_section_records.py` -> `DATA_DRIVEN_EDIT_KINDS` |
| `DEFAULT_MODEL` | `jev_decision_model_client.py` -> `DEFAULT_JEV_MODEL`; `llm_model_settings.py` -> `DEFAULT_OPENROUTER_MODEL` |
| `DIRECTIVES` | `template_directive_masking.py` -> `TEMPLATE_DIRECTIVE_PATTERNS`; `indexability_check.py` -> `ROBOTS_DIRECTIVE_NAMES` |
| `DOCS_SITE_MARKERS` | `repository_snapshot.py` -> `DOCS_SITE_CONFIG_FILE`; `source_index.py` -> `DOCS_SITE_CONFIG_FILE_OR_STARLIGHT` |
| `EDIT_KINDS` | `report_schema_validation.py` -> `REPORT_SCHEMA_EDIT_KINDS`; `gap_answer_validation.py` -> `GAP_ANSWER_EDIT_KINDS`; `edit_verification.py` -> `VERIFIABLE_EDIT_KINDS` |
| `ENTITY_TYPES` | `brand_entity_signals_collector.py` -> `BRAND_ENTITY_SCHEMA_TYPES`; `structured_data_check.py` -> `ENTITY_TYPE_BY_SITE_TYPE` |
| `FRONT_MATTER` | `page_inventory.py` -> `YAML_OR_TOML_FRONT_MATTER`; `markdown_parser.py` -> `YAML_OR_TOML_FRONT_MATTER_SAME_FENCES` |
| `HEAD_TAGS` | `page_value_extraction.py` -> `HEAD_ELEMENT_TAGS`; `attribution_candidate_finder.py` -> `HEAD_CONTAINER_COMPONENT_TAGS` |
| `HOSTING_FILES` | `hosting_detection.py` -> `HOSTING_CONFIG_FILE_PATTERNS`; `head_tag_recipes.py` -> `HEADER_HOSTING_CONFIG_FILE_PATTERNS` |
| `HTML_TAG` | `page_inventory.py` -> `HTML_OPENING_TAG`; `json_ld_vocabulary.py` -> `ANY_HTML_TAG` |
| `INTENTS` | `gap_answer_validation.py` -> `GAP_ANSWER_INTENTS`; `candidate_validation.py` -> `KEYWORD_INTENT_VALUES`; `article_planner.py` -> `ARTICLE_SEARCH_INTENTS`; `search_intent_check.py` -> `PAGE_SEARCH_INTENTS` |
| `ISO_DATE` | `json_ld_vocabulary.py` -> `ISO_8601_DATE_OR_DATETIME`; `html_content_extractor.py` -> `ISO_DATE_IN_TEXT` |
| `LIMITS` | `gap_task_prompts.py` -> `GAP_TASK_PROMPT_LIMITS`; `docker_container_command_runner.py` -> `CONTAINER_RESOURCE_LIMIT_ENV_VARS`; `keyword_generation_limits.py` -> `KEYWORD_GENERATION_LIMITS`; `content_policy.py` -> `PAGE_CONTENT_LIMITS` |
| `LINK_TAGS` | `page_value_extraction.py` -> `LINK_COMPONENT_TAGS`; `link_attributor.py` -> `LOWERCASE_LINK_AND_BUTTON_TAGS` |
| `MARKUP_LANGUAGES` | `signal_profile_runner.py` -> `MARKUP_LANGUAGE_NAMES`; `markup_language_parser.py` -> `MARKUP_LANGUAGE_BY_EXTENSION` |
| `MEDIA` | `static_inventory.py (DEPRECATED)` -> `MEDIA_TAG_NAMES`; `page_inventory.py` -> `MEDIA_ELEMENT_TAG` |
| `METHODS` | `script_policy.py (DEPRECATED)` -> `ALLOWED_METHOD_NAMES`; `site_model_validation.py` -> `VALUE_EXTRACTION_METHODS` |
| `MISSING_MODEL_KEY` | `keyword_research_settings.py` -> `MISSING_MODEL_KEY_FOR_KEYWORDS_MESSAGE`; `seo_optimization/__main__.py` -> `MISSING_MODEL_KEY_FOR_CONTENT_WRITER_MESSAGE` |
| `PAGE_TYPES` | `content_policy.py` -> `CONTENT_PAGE_TYPES`; `json_ld_vocabulary.py` -> `SCHEMA_ORG_WEB_PAGE_TYPES` |
| `PAGE_TYPE_INTENTS` | `candidate_validation.py` -> `CANDIDATE_INTENTS_BY_PAGE_TYPE`; `accept_reject_decision.py` -> `ACCEPTED_INTENTS_BY_PAGE_TYPE` |
| `PLACEHOLDER` | `route_rows_and_file_routing.py` -> `ROUTE_PARAMETER_PLACEHOLDER`; `json_ld_vocabulary.py` -> `UNFILLED_TEMPLATE_PLACEHOLDER`; `content_quality_check.py` -> `LOREM_IPSUM_PLACEHOLDER_TEXT` |
| `PLAN_SCHEMA` | `article_planner.py` -> `ARTICLE_PLAN_SCHEMA`; `page_plan_check.py` -> `PAGE_PLAN_SCHEMA` |
| `QUESTION_WORDS` | `google_autocomplete_questions_client.py` -> `AUTOCOMPLETE_QUESTION_PREFIXES`; `keyword_text_checks.py` -> `QUESTION_WORDS_BY_LANGUAGE`; `text_tokenization.py` -> `QUESTION_AND_FILLER_WORDS` |
| `RUN_ORDER` | `seo_signal_collector_factory.py` -> `COLLECTOR_RUN_ORDER`; `seo_check_factory.py` -> `CHECK_RUN_ORDER` |
| `SCHEMA` | `site_facts_and_planning_index.py` -> `SITE_MODEL_SCHEMA_VERSION`; `onpage_report_writer.py` -> `ONPAGE_REPORT_SCHEMA_VERSION` |
| `SCHEMAS` | `report_schema_validation.py` -> `EXPLORATION_REPORT_SCHEMAS`; `gap_answer_validation.py` -> `GAP_ANSWER_SCHEMAS` |
| `SCHEMA_VERSION` | `repo_context_writer.py` -> `REPO_CONTEXT_SCHEMA_VERSION`; `report_schema_validation.py` -> `EXPLORATION_SCHEMA_VERSION`; `keyword_research/keyword_domain_models.py` -> `KEYWORD_RESEARCH_SCHEMA_VERSION` |
| `SHELL_FILE` | `edit_scope_annotation.py` -> `APP_SHELL_OR_ROOT_LAYOUT_FILE`; `shared_element_marking.py` -> `SHELL_LAYOUT_OR_PARTIAL_FILE` |
| `SITE_TYPES` | `business_profile_validation.py` -> `BUSINESS_PROFILE_SITE_TYPES`; `content_policy.py` -> `CONTENT_SITE_TYPES` |
| `SKILL` | `business_profiler.py` -> `BUSINESS_PROFILE_SKILL_NAME`; `llm_keyword_generator.py` -> `KEYWORD_IDEATION_SKILL_NAME` |
| `SKIP_TEXT` | `rendered_html_summary.py` -> `NON_TEXT_TAGS`; `page_inventory.py` -> `CODE_LIKE_OR_EMPTY_TEXT` |
| `STAGES` | `site_model_workflow.py` -> `SITE_MODEL_STAGES`; `search_intent_check.py` -> `BUYER_JOURNEY_STAGES` |
| `STOP` | `keyword_and_entity_shards.py` -> `KEYWORD_SHARD_STOPWORDS`; `gap_answer_validation.py` -> `TOPIC_QUERY_STOPWORDS` |
| `STOPWORDS` | `eeat_and_keyword_profiles.py` -> `KEYWORD_PROFILE_STOPWORDS`; `keyword_extraction.py` -> `KEYWORD_EXTRACTION_STOPWORDS`; `derived_keyword_metrics.py` -> `KEYWORD_METRIC_STOPWORDS`; `hard_rejection_gates.py` -> `REJECTION_GATE_STOPWORDS`; `keyword_text_normalization.py` -> `KEYWORD_COMPARISON_STOPWORDS`; `text_tokenization.py` -> `CONTENT_CHECK_STOPWORDS` |
| `TIERS (all tiers)` | `llm_model_settings.py` -> `MODEL_TIERS` |
| `UNITS` | `number_grounding.py` -> `NUMBER_WORD_VALUES`; `offer_and_rating_facts.py` -> `BILLING_PERIOD_UNIT_CODES` |
| `USER_AGENT` | `link_checker.py` -> `LINK_CHECKER_USER_AGENT`; `competitor_fetcher.py` -> `COMPETITOR_FETCHER_USER_AGENT` |
| `WORD` | `keyword_extraction.py` -> `WORD_STARTING_WITH_LETTER`; `keyword_text_normalization.py` -> `ALPHANUMERIC_WORD_WITH_APOSTROPHE` |
| `YEAR` | `number_grounding.py` -> `FOUR_DIGIT_YEAR_IN_TEXT`; `article_rules.py` -> `FOUR_DIGIT_YEAR_EXACT` |

## Large modules split into packages (same functions, one job per module)

| Old module | New package (`src/seo_agents/codebase_exploration/...`) |
| --- | --- |
| `repo_analysis/tools/parsing/element_index.py` | `source_code_analysis/source_parsing/element_index/` (entry: `element_index_builder.py`; `SourceFileParserFactory`, `DataFileStringExtractorFactory`) |
| `repo_analysis/tools/routing/framework_route_adapters.py` | `source_code_analysis/route_discovery/framework_route_adapters/` (entry: `framework_route_adapter_factory.py`; `FrameworkRouteAdapterFactory`) |
| `repo_analysis/site_model/source_lens.py` | `site_model/source_lens/` (entry: `source_lens.py`) |
| `repo_analysis/site_model/value_attribution.py` | `site_model/value_attribution/` (entry: `served_value_attributor.py`) |
| `repo_analysis/measurement/site_server.py` | `live_site_measurement/site_build_and_serve/` (entry: `site_builder_and_server.py`; `SiteServingStrategyFactory` + five `*Strategy` classes, `PackageManagerFactory`) |
| `repo_analysis/site_model/site_model_builder.py` | `site_model/site_model_builder.py` (entry: `explore_site`, `site_facts`, `planning_index`) + `site_model/site_model_settings.py` + `site_model/site_model_assembly/` (page assembly, profiles, verification, validation, scope, ...) |
| `repo_analysis/output/exploration_writer.py` | `exploration_report_writers/exploration_writer.py` (IO + tool) + `exploration_report_writers/exploration_shards/` (`ExplorationShardRegistry`, `ExplorationShardBuilder` + one mixin per shard family) |
| `site_model/site_model_workflow.py` (stages + graph) | `site_model/site_model_workflow.py` (graph only: `SiteModelWorkflow`, `build_site_graph`, `run_site_graph`, Send routers) + `site_model/site_model_stages/` (one module per stage class, `site_model_state.py`, `crawl_url_selection.py`, `gap_suggested_instances.py`; `SiteModelStageFactory`) |
| `deprecated_llm_category_extractors/offline_react_extractor/react_source_evaluator.py` | `deprecated_llm_category_extractors/offline_react_extractor/react_source_evaluator/` (DEPRECATED: `tree_sitter_node_access.py`, `evaluated_values.py`, `source_module.py`, `source_module_loader.py`, `react_source_evaluation_engine.py` + `pattern_binder.py`, `function_invoker.py`, `expression_evaluator.py`, `call_expression_evaluator.py`, `jsx_element_evaluator.py`, `composed_tree_inventory.py`, `react_app_discovery.py`, `application_pages.py`) |
| `deprecated_llm_category_extractors/langchain_repository_tools.py` | `deprecated_llm_category_extractors/langchain_repository_tools/` (DEPRECATED: `tool_output_budget.py`, `model_regex_safety.py`, `repository_summary.py`, `repository_toolset.py`) |

Helpers renamed when they became shared across modules: `_theme_root` -> `theme_root`, `_resolve_refs` -> `resolve_refs`,
`_link_components` -> `link_components`.
In `source_lens/`: `Context` -> `SourceLensContext`, `PageResolver` -> `PageExpressionResolver`, `source_lens()` ->
`extract_source_lens()`. `ServedValueAttributor` now composes `AttributionCandidateFinder`, `AttributionDecider`, `LinkAttributor`.
In `site_build_and_serve/`: `build_and_serve()` tries `SiteServingStrategyFactory.create_all_in_order()` (`DeployedSiteUrlStrategy`,
`ServerRuntimeSourceOnlyStrategy`, `PrebuiltStaticFilesStrategy`, `BuildDisabledSourceOnlyStrategy`,
`InstallBuildAndPreviewStrategy`) on one `SiteServingRequest`; `install_command()` delegates to `PackageManagerFactory`
(`NpmPackageManager`, `PnpmPackageManager`, `YarnPackageManager`, `BunPackageManager`).
The settings block of `explore_site()` became `site_model_settings.resolve_site_model_settings()`.
`build_exploration()` builds shards through `ExplorationShardRegistry.build_all()`; `exploration_report_writers/__init__.py`
no longer re-exports `load_exploration_planner_view` / `write_exploration` (import them from `exploration_writer.py`).
In `site_model_stages/`: `create_site_model_stages(gap_resolver)` -> `SiteModelStageFactory(gap_resolver).create_all_in_run_order()`
(registry `STAGES_IN_RUN_ORDER`; `create(stage_name)` builds one stage by graph node name). Graph node names are unchanged; the module constant `STAGES` is now `SITE_MODEL_STAGES`.

Read side and JSON-LD (paths relative to `src/seo_agents/`):

| Old module | New modules |
| --- | --- |
| `exploration_report_reader/exploration_reports_loader.py` (loader + page readers + selection) | `exploration_report_reader/exploration_reports_loader.py` (`ExplorationReports`, `load_reports`, `load_exploration_site_shards`, `load_keyword_map`, `ExplorationReportsLoader`) + `page_field_accessors.py` (`value`, `whitespace_collapsed_text_or_none`, `page_title`, `headings`, `current_sections`, `visible_strings`, `page_video_rows`, ...) + `exploration_report_lookups.py` (`keyword_plan`, `exploration_site`, `route_record`, `site_assets`, `site_urls`, `measured_site_origin`) + `page_selection.py` (`selectable`, `select_page_ids`) |
| `exploration_report_reader/page_context_builder.py` (context + brand/site type + origin + links) | `exploration_report_reader/page_context_builder.py` (`build_page_context`, `PageContextBuilder`) + `canonical_origin.py` + `brand_and_site_type_detection.py` (`brand_candidates`, `profile_urls`, `site_type_guess`, `TITLE_SPLIT`, `LOGOISH`) + `page_link_records.py` (`link_records`, `external_link_rows`, `page_link_graph_fields`) + `site_page_status_map.py` (`site_pages`, `page_record_has_noindex`, `page_redirect_target`) + `heading_and_section_records.py` + `keyword_plan_normalizer.py` + `page_brief_and_facts.py` (`page_brief`, `facts`) |
| `seo_optimization/json_ld_structured_data/visible_page_facts.py` | `seo_optimization/json_ld_structured_data/visible_page_facts/` (no entry module; one module per fact family: `page_text_facts.py`, `identity_and_contact_facts.py`, `image_and_video_facts.py`, `publication_date_facts.py`, `offer_and_rating_facts.py`, `software_application_facts.py`, `how_to_and_faq_facts.py`, `showcase_facts.py`, `breadcrumb_and_child_page_facts.py`) |
| `seo_optimization/json_ld_structured_data/json_ld_validation_rules.py` | `json_ld_validation_rules.py` (entry: `validate`, `errors_of`, `prune`, `strip_refs`, the shared node walk) + `json_ld_vocabulary.py` (`CONTEXT`, type families, patterns, `types_of`, `is_ref`, `lowercase_unicode_words_without_tags`, `plain_text`) + `json_ld_property_checks.py` (`Issues` + shared checks) + `json_ld_type_rules.py` (`JsonLdTypeRuleRegistry` + one rule class per @type family) |

In `json_ld_structured_data/`: the per-@type branches of `_check_node` became rule classes (`WebPageRule`, `WebSiteRule`,
`OrganizationOrPersonRule`, `BreadcrumbListRule`, `ArticleRule`, `FaqPageRule`, `HowToRule`, `ProductOrSoftwareApplicationRule`,
`RatingRule`, `CarriedAggregateRatingRule`, `VideoObjectRule`, `ImageObjectRule`, `ItemListRule`, `ContactPointRule`,
`QaPageRule`, `WebSiteSearchActionRule`) applied in `JsonLdTypeRuleRegistry.RULES_IN_ORDER` (same order and messages as
before); the inner `need()` closure became `require_property()`. Helpers renamed when they became shared across modules:
`_values` -> `as_list`, `_check_url` -> `check_url_values`, `_check_text` -> `check_text_values`, `_visible` -> `is_visible`,
`_check_rating` -> `check_rating`, `_check_offer` -> `check_offer`. Callers now use `visible_page_facts.<family>_facts.<fn>`
and `json_ld_vocabulary.<name>` instead of `visible_page_facts.<fn>` / `json_ld_validation_rules.<name>`.

Keyword research (paths relative to `src/seo_agents/keyword_research/`):

| Old module | New modules |
| --- | --- |
| `keyword_research_nodes.py` (11 node classes + pool helpers) | `keyword_research_nodes/` (one module per node: `load_node.py`, `business_profile_node.py`, `competitor_discovery_node.py`, `research_loop_node.py`, `map_node.py`, `write_node.py`, `generate_node.py`, `expand_node.py`, `enrich_node.py` (+ `merge_trends`), `judge_node.py` (+ `missing_verdict`), `finish_node.py`; `keyword_research_node_factory.py` (`KeywordResearchNodeFactory`), `site_accepted_keywords.py` (`SiteAcceptedKeywords`), `page_candidate_pool.py` (`admit`, `relevance_order`), `utc_timestamp.py` (`now`)); `should_continue` moved to `keyword_research_state.py` |
| `keyword_data_collection/keyword_data_aggregator.py` (aggregator + per-provider enrichment) | `keyword_data_aggregator.py` (`KeywordDataAggregator`, `parse_serp`, `tail_of`) + `keyword_enrichment_strategies.py` (`KeywordEnrichmentStrategy`, `DataForSeoKeywordEnrichment`, `GoogleAdsKeywordEnrichment`, `SearchConsoleKeywordEnrichment`) + `keyword_enrichment_strategy_factory.py` (`KeywordEnrichmentStrategyFactory`) + `provider_response_readers.py` (`provider_provenance`, `record_provider_failure`, `intent_of`, `labs_intent`, `volume_kd_note`) |
| `keyword_page_assignment/keyword_to_page_assigner.py` (one class: cannibalization + primaries + plans + gaps + clusters) | `keyword_to_page_assigner.py` (`KeywordToPageAssigner`, `MappingResult`) + `cannibalization_resolver.py` (`CannibalizationResolver`, `serp_urls`) + `primary_keyword_selector.py` (`PrimaryKeywordSelector`) + `page_keyword_plan_builder.py` (`PageKeywordPlanBuilder`) + `content_gap_finder.py` (`ContentGapFinder`) + `topic_cluster_builder.py` (`TopicClusterBuilder`) + `keyword_record_accessors.py` (`slot_of`, `final_status`, `judgment`, `metric`, `as_intent`, `demote`, `keyword_strength`, `SLOTS`, `*_KEYS`) |
| `keyword_candidate_generation/candidate_validation.py` (all validators) | `candidate_validation.py` (`validate_candidates`, `CandidateBatch`, `clean_needs`) + `business_profile_validation.py` (`validate_business_profile`) + `keyword_text_checks.py` (`normalize_keyword`, `matches_language`, `reads_as_question`, `competitor_terms`, ...) + `metric_field_guard.py` (`metric_errors`) + `keyword_generation_limits.py` (`LIMITS`) |

In `keyword_research/`: the node lists in `build_graph()` / `build_page_loop()` became
`KeywordResearchNodeFactory.create_site_nodes_in_graph_order()` / `create_page_loop_nodes_in_graph_order()` (registries
`SITE_NODES_IN_GRAPH_ORDER`, `PAGE_LOOP_NODES_IN_GRAPH_ORDER`; same node names and edges). `KeywordResearchWorkflow`'s
`_accepted` dict + lock and `register_accepted()` / `site_accepted()` became `SiteAcceptedKeywords` (handed to
`GenerateNode` and `JudgeNode` by the factory); `workflow.out_dir = ...` in `LoadNode` became
`workflow.set_judge_evidence_dir(...)` (attribute `judge_evidence_dir`). `KeywordDataAggregator._enrich_dataforseo` /
`_enrich_ads` / `_enrich_gsc` became the three enrichment strategies; `_prov` -> `provider_provenance`, `_fail` ->
`record_provider_failure`. `KeywordToPageAssigner.strength` -> `keyword_strength()`; `resolve_cannibalization`,
`one_primary_per_page`, `build_plans`, `content_gaps`, `assign_clusters` moved to the collaborator classes above.

## Codebase exploration audit fixes (agent Q, 2026-11-06)

Paths relative to `src/seo_agents/codebase_exploration/`. Behaviour unchanged (same JSON, same log lines).

| Old | New |
| --- | --- |
| `live_site_measurement/rendered_html_summary.py` | `live_site_measurement/html_summarizer.py` (file now matches `HtmlSummarizer`) |
| `deprecated_llm_category_extractors/runtime_observation.py` | `deprecated_llm_category_extractors/runtime_observer.py` (`RuntimeObserver`; tool key `runtime_observation` kept) |
| `.../framework_route_adapters/route_adapter_registry.py` | `.../framework_route_adapters/framework_route_adapter_factory.py` (`FrameworkRouteAdapterFactory`, `FrameworkRouteAdapters`) |
| `.../element_index/template_directive_masking.py` `TemplateBraceMasker` | `.../element_index/template_brace_masker.py` (the `{{ }}` / `{% %}` directive `mask()` stays) |
| `.../element_index/same_file_data_flow.py` `DataFlow`, `apply_dataflow` | `.../element_index/element_value_source_resolver.py` `ElementValueSourceResolver`, `resolve_element_value_sources` |
| `.../element_index/element_record_building_blocks.py` | `element_record_fields.py` + `line_map.py` (`LineMap`) + `element_section_and_heading_inference.py` (`section_for`, `heading_level`, `SEMANTIC_SECTION_TAGS`) |
| `site_model/site_model_assembly/eeat_and_keyword_profiles.py` | `eeat_candidates.py` + `keyword_profile.py` |
| `static_site_file_server.py` `html_root`, `unbuilt`, `spa_rewrite_configured` | `live_site_measurement/site_build_and_serve/built_html_root_detection.py` |
| `signal_profile_runner.py` comment syntax (`comment_ranges`, `in_comment`, `COMMENT_SYNTAX_RULES_IN_PRIORITY_ORDER`) | `source_code_analysis/signal_profiles/source_comment_ranges.py` |
| `site_model/url_manifest.py` `catch_all_rewrites`, `CATCH_ALL_REWRITE_RULES_IN_PRIORITY_ORDER` | `source_code_analysis/repository_snapshot/hosting_config_parsing.py` (moved as is) |
| `signal_profile_route_discovery.py` `join_route`, `parse_jsx_routes`, `RouteObjectTreeParser`, `django_route_spans_by_file`, `rails_route_spans` (+ `RAILS_ROUTE_LINE_RULES_IN_PRIORITY_ORDER`), `next_config` | `source_code_analysis/route_discovery/route_declaration_parsers/`: `route_path_joining.py`, `jsx_route_parser.py`, `route_object_tree_parser.py`, `django_include_graph_parser.py`, `rails_route_dsl_parser.py`, `next_config_parser.py` (`DECLARED_ROUTE_PARSERS` + the three phases stay) |
| `offline_react_extractor/static_inventory.py` `PageParser` | `jsx_page_inventory_parser.py` `JsxPageInventoryParser`; also split out `static_route_discovery.py` (`routes`, `source_files`), `jsx_import_resolution.py` (`import_map`), `media_item_details.py` (`media_details`), `category_inventory_fields.py` (`CATEGORY_INVENTORY_RULES_IN_PRIORITY_ORDER`), `media_asset_manifest.py` (`asset_manifest`); `pages()` / `inventory()` stay |
| `evaluated_values.py` `Unknown`, `Function`, `Element`, `Setter`, `Response`, `Promise` | `UnknownEvaluatedValue`, `EvaluatedJsFunction`, `EvaluatedJsxElement`, `EvaluatedStateSetter`, `EvaluatedFetchResponse`, `EvaluatedJsPromise` |
| `site_model_state.py` `SiteState` | `SiteModelState` |
| `gap_result_applier.apply` (5-branch `task['task']` if-chain) | `apply_gap_answer_to_page` + `GAP_RESULT_APPLIERS_BY_TASK_KIND` (one named function per task kind) |
| `call_expression_evaluator._string_or_list_method` (8-branch `method ==` chain) | `JS_STRING_LIST_METHODS_BY_NAME` (one `_js_*` function per method) |
| `llm_category_extractor.run_exploration_agent` body (102 lines) | `ExplorationAttemptLoop` (`build_agent`, `run_attempt`, `handle_missing_plan`, `handle_rejection`, `verified_result`); the function stays as the entry |
| `category_report_verification.validate_observations` nested `relationships` / `evidence` closures | `ContentSourceRelationshipValidator`, `EvidenceLocationValidator` |
| `jsx_element_evaluator.evaluate_element` (63 lines) | named steps `_is_route_for_another_url`, `_evaluate_attributes`, `_record_click_state_changes`, `_evaluate_children`, `_render_component`, `_build_element` |
| `repo_context_writer.build_repo_context` (72 lines) | named steps `_signal_results_by_collector`, `_collector_gaps`, `_truncated_signal_ids`, `_file_entries`, `_compact_references`, `_repository_section`, `_summary_section`; variable `agents` -> `collector_results` (JSON key `agents` kept) |
| `site_model_workflow.SITE_MODEL_STAGES` (built at import, default argument) | `build_site_graph(stages=None)` / `run_site_graph(stages=None)` build a fresh stage set from `SiteModelStageFactory` |
| inline `UrlManifestBuilder()` in `BuildServeStage`, `ElementIndexBuilder()` in `CodebaseExplorationWorkflow` / `LlmCategoryExtractionWorkflow`, `LlmCategoryExtractor(key)` in `CategoryExtractionNode`, `PROCESS_TREE_SITTER_PARSER_CACHE` in `JsxTsxParser` / `SpaRouterFileReader` | constructor parameters `url_manifest_builder`, `element_index_builder`, `category_extractor_factory`, `parser_cache` (lazy / process-wide defaults) |

## Audit fixes outside codebase_exploration (agent R, 2026-11-07)

Paths relative to `src/seo_agents/`. Behaviour identical (see solid-module-review.md, "Third pass").

| Old | New |
| --- | --- |
| `keyword_research/contracts.py` | `keyword_research/keyword_domain_models.py` (enums, dataclasses, `to_dict`, `KEYWORD_RESEARCH_SCHEMA_VERSION`) + `keyword_research_protocols.py` (`ResearchToolkit`, `KeywordGenerator`, `KeywordJudge`, `KeywordGeneratorWithResearchContext`) + `keyword_report_metadata_types.py` (`Reports*`) |
| `seo_optimization/seo_check_framework/check_result_helpers.py` | `check_result_shape.py` (`check_result`, `strings_in`) + `prior_check_result_readers.py` + `page_type_classification.py` (`page_type`, `PAGE_TYPE_RULES_IN_PRIORITY_ORDER`) + `page_context_readers.py` + `check_change_targets.py` |
| `check_result_helpers.result` | `check_result_shape.check_result` |
| `seo_optimization/content_validation/content_validators.py` (39 functions) | `ContentValidators` Tool wrapper (delegates) + `text_tokenization.py`, `answer_shape_checks.py`, `number_grounding.py`, `keyword_density.py`, `keyword_coverage_checks.py`, `link_and_anchor_checks.py`, `content_block_checks.py` |
| `content_validators.require` / `grounded` / `numbers` / `similar` | `answer_shape_checks.require_json_keys` / `number_grounding.require_numbers_grounded` / `number_grounding.extract_numbers` / `text_tokenization.token_jaccard_similar` |
| `content_validators.block_texts` if-chain, `BLOCK_SHAPE_RULES_IN_PRIORITY_ORDER` | `content_block_checks.BLOCK_TEXTS_READER_BY_TAG`, `BLOCK_SHAPE_CHECK_BY_TAG` |
| `article_renderer.block_md` if-chain | `BLOCK_MARKDOWN_RENDERER_BY_TAG` |
| `expected_page_preview_renderer.block` if-chain | `BLOCK_HTML_RENDERER_BY_TAG` |
| `page_brief_selector.site_page_type_from_path` if-chain | `SITE_PAGE_TYPE_RULES_IN_PRIORITY_ORDER` |
| `derived_keyword_metrics.serp_page_type_guess` if-chain | `SERP_PAGE_TYPE_RULES_IN_PRIORITY_ORDER` |
| `model_call_retry.classify_error` if-chain | `ERROR_CLASSIFICATION_RULES_IN_PRIORITY_ORDER` (+ `ProviderErrorFacts`) |
| `keyword_report_writer.filter_stage` if-chain | `FILTER_STAGE_RULES_IN_PRIORITY_ORDER` |
| `change_operations.infer_scope` if-chain | `EDIT_SCOPE_RULES_IN_PRIORITY_ORDER` |
| `site_wide_change_builder.served_state` status branches | `SERVED_STATE_RULES_IN_PRIORITY_ORDER` |
| `candidate_validation.candidate_error` (17 guards) | `CANDIDATE_RULES_IN_PRIORITY_ORDER` (`CandidateRule` over `CandidateUnderReview`) |
| `structured_data_check.schema_page_kind` if-chain | `SCHEMA_PAGE_KIND_RULES_IN_PRIORITY_ORDER` |
| `structured_data_check.check_structured_data` (79 lines) | `assemble_json_ld_graph()` (`JsonLdGraphAssembly`) + `validation_summary()` |
| `cached_http_transport.provider_env_flag` / `env_number` | `external_service_clients/keyword_data_apis/provider_env_settings.py` |
| `cached_http_transport.refresh_access_token` / `GOOGLE_TOKEN_URL` | `external_service_clients/keyword_data_apis/google_oauth_token_refresher.py` |
| `cached_http_transport.utc_now` | `shared/workflow_support/utc_timestamp.py` |
| `keyword_data_collection/provider_response_helpers.py` | `keyword_data_collection/provider_response_readers.py` |
| `keyword_page_assignment/keyword_record_helpers.py` | `keyword_page_assignment/keyword_record_accessors.py` |
| `new_article_generation/html_extractor.py`, `_Parser` | `new_article_generation/html_content_extractor.py`, `_ArticleHtmlParser` |
| `new_article_generation/competitor_analyzer.py` | `new_article_generation/competitor_pattern_analyzer.py` |
| `shared/config/llm_model_settings.AgentModelSettings` | `shared/config/agent_model_settings.AgentModelSettings` |
| `page_field_accessors.value` / `reference` / `head` | `field_value` / `field_edit_reference` / `head_field` |
| `page_brief_and_facts.facts` | `numbered_page_facts` |
| `site_wide_change_builder.qa_check_data` | `qa_check_result_data` |
| `onpage_reports_git_publisher.git` | `run_git_command` |
| `json_ld_property_checks.Issues` | `JsonLdIssueCollector` |
| `accept_reject_decision._n` | `_noul_answer` |
| `agent_tool_registry._CE` / `_KR` | `CODEBASE_EXPLORATION_PACKAGE` / `KEYWORD_RESEARCH_PACKAGE` |
| (new constructor parameters) | `KeywordToPageAssigner(cannibalization_resolver=None)`, `KeywordResearchWorkflow(site_accepted_keywords=None, node_factory_class=None)`, `JevDecisionModelClient(payload_log=None)`, `DataForSEOClient` / `GoogleAdsKeywordPlannerClient` / `GoogleSearchConsoleClient(verifier=None)`, `ChatModelFactory(verifier=None, usage_tracker_factory=None)` |

## Codebase exploration audit fixes, second pass (agent S, 2026-11-07)

Paths relative to `src/seo_agents/codebase_exploration/`. Behaviour identical (old-vs-new equivalence on the fixture
snapshot, the test suite and targeted random inputs; see solid-module-review.md).

| Old | New |
| --- | --- |
| `source_code_analysis/repository_snapshot/repository_constants.py` | `snapshot_path_filters.py` (`SKIP_DIRS`, `TEXT_EXTS`) + `repository_path_resolution.py` (`resolve_repo_path`, `path_relative_to_repo`) in the same folder; `REPORT_FILES` -> `deprecated_llm_category_extractors/legacy_report_file_names.py` |
| `deprecated_llm_category_extractors/initial_response.py` `origin`, `route_pattern`, `resolve_destination` | `deprecated_llm_category_extractors/url_origin_resolution.py` `origin`, `is_route_pattern`, `resolve_destination` |
| `ROUTE_ADAPTERS_BY_FRAMEWORK` values (adapter functions) + identity whitelist `{next_routes, astro_routes, ...}` in `_site_rows` | `RouteAdapterRegistration(adapter, emits_data_link_instances)` entries; `FrameworkRouteAdapterFactory.supports()` / `create()` / `emits_data_link_instances()` |
| inline `FrameworkRouteAdapterFactory()` / direct `ROUTE_ADAPTERS_BY_FRAMEWORK` reads in `_sites`, `_site_rows`, `adapter_routes` | `FrameworkRouteAdapters(adapter_factory=None)` -> `adapter_routes(files, fingerprint, adapter_factory=None)` -> `_sites` / `_site_rows` |
| inline `SourceFileParserFactory()` / per-file `DataFileStringExtractorFactory()` | `ElementIndexBuilder(parser_factory=None, data_extractor_factory=None)` -> `build_element_index(snapshot, parser_factory, data_extractor_factory)` -> `index_data_file(..., extractor_factory)` |
| `SiteServingStrategyFactory.create_all_in_order()` inside `build_and_serve` | `SiteBuilderAndServer(strategy_factory=None)` -> `build_and_serve(..., strategy_factory=None)` |
| `ExplorationAttemptLoop`: inline `EnvironmentVerifier()`, `InputVerifier()`, `ExtractionScriptChecker(...)`, `RepositoryToolset(...)` | constructor parameters `environment_verifier`, `input_verifier`, `script_checker_factory`, `toolset_factory` (same defaults); `run_exploration_agent` stays the entry |
| `hosting_config_parsing._server_config` if/continue ladder | `ServerConfigDirectiveRule` + `SERVER_CONFIG_DIRECTIVE_RULES_IN_PRIORITY_ORDER` (one named function per directive) via `first_matching_rule` |
| `hosting_config_parsing._js_config` (four frameworks in one function) | `_next_style_redirect_and_rewrite_functions`, `_nuxt_route_rules`, `_astro_redirects`, `_gatsby_create_redirect_calls` + `JS_CONFIG_REDIRECT_PARSERS_IN_ORDER` (`JsConfigRedirectParser`; every applicable parser runs) |
| `hosting_config_parsing.redirect_rules` six `for path in index.paths(...)` loops | `REDIRECT_PARSERS_BY_FILE_PATTERN` (`RedirectConfigFiles`: patterns, parser, exclude_docs, accepts_text) |
| `source_file_parser_factory.language_for` if-chain | `LanguageRule` + `LANGUAGE_RULES_IN_PRIORITY_ORDER`, `MARKUP_LANGUAGE_BY_EXTENSION` as the fallback |
| href ladders in `page_value_extraction.classify_href_with_resources`, `page_inventory.classify_href_without_hosts`, `image_and_link_shards.link_kind` | shared `source_code_analysis/page_content/href_kind_rules.py` (`HrefKindRule`, `ACTION_SCHEME_RULE`, `FRAGMENT_RULE`, `is_contact_href`, `is_fragment_href`, `href_kind()`) + `SOURCE_HREF_KIND_RULES_IN_PRIORITY_ORDER`, `INVENTORY_HREF_KIND_RULES_IN_PRIORITY_ORDER`, `LINK_KIND_RULES_IN_PRIORITY_ORDER` |
| `live_site_probes.served_file_state` if-chain | `ServedFileStateRule` + `SERVED_FILE_STATE_RULES_IN_PRIORITY_ORDER` |
| `edit_verification.verify_edit` grounding ladder | `EditGroundingCase` + `EditGroundingRule` + `EDIT_GROUNDING_RULES_IN_PRIORITY_ORDER` |
| `route_rows_and_file_routing.row`, `roots` | `route_row_record`, `framework_marker_root_directories` |
| `element_value_source_resolver.navigate` | `literal_value_at_token_path` |
| `built_html_root_detection.unbuilt` | `is_unbuilt_source_shell` |
| `html_summarizer.finalize` | `derive_head_fields_from_meta_rows` |
| `shard_json_formatting.scrub`, `dumps` | `strip_repository_root_paths`, `compact_or_indented_json` |
| `exploration_manifest.manifest` | `build_manifest_shard` |
| `issue_ranking.issue` | `issue_record` |
| `source_bracket_matching.top_level` | `blank_nested_bracket_contents` |
| `gap_task_solver.majority` | `majority_vote_per_enum_field` |
| `cross_report_references.brief` | `truncate_until_json_fits` |

## Audit fixes outside codebase_exploration, second pass (agent T, 2026-11-07)

Paths relative to `src/seo_agents/`. Behaviour identical (old-vs-new equivalence on the test suite, the 19-site
snapshot and targeted random inputs; see solid-module-review.md, "Fourth pass").

| Old | New |
| --- | --- |
| `qa_consolidation_check.checklist`: `items` dict + `after_fields` dict + four `if key == ...` overrides | `CHECKLIST_ITEMS` tuple of `ChecklistItem(name, is_met_before, after_fields, after_outcome=None)` over `ChecklistPageFacts` |
| `qa_consolidation_check.outcome` | `change_state_for_fields` |
| `accept_reject_decision.rejection_reasons` / `review_reasons` if-chains | `REJECT_ROWS` (`RejectRow(row_id, code, matches, reason)`, R1-R10) / `REVIEW_ROWS` (`ReviewRow`, V1-V4); `unsettled_questions()` |
| `hard_rejection_gates.run_gates` (one block per gate) | `HARD_GATES` tuple of gate functions (`low_volume_gate` ... `serp_dominated_gate`, `missing_data_soft_flag`) over `GateInputs` |
| `head_tag_recipes.recipe_key` if-chain | `RECIPE_KEY_RULES_IN_PRIORITY_ORDER` (`RecipeKeyRule` over `StackSignals`), `local_recipe_key_for_primary` |
| `head_tag_recipes.hosting` | `exploration_report_reader/hosting_platform_detection.detect_hosting_platform` (`HOSTING_RULES_IN_PRIORITY_ORDER` from `HOSTING_RESPONSE_HEADER_SIGNS` + `HOSTING_CONFIG_FILE_PATTERNS`) |
| `head_tag_recipes.HEADER_HOSTING_CONFIG_FILE_PATTERNS` | `hosting_platform_detection.HOSTING_CONFIG_FILE_PATTERNS` |
| `head_tag_recipes.REDIRECT_WHERE` / `SOFT_404_WHERE` / `HEADERS_WHERE` / `headers_where` | `exploration_report_reader/hosting_config_locations.REDIRECT_CONFIG_LOCATION_BY_HOSTING` / `SOFT_404_FIX_LOCATION_BY_HOSTING` / `RESPONSE_HEADER_CONFIG_LOCATION_BY_HOSTING` / `response_header_config_location` |
| `image_alt_and_internal_links_check.image_alt_quality_status` if-chain | `ALT_QUALITY_RULES_IN_PRIORITY_ORDER` |
| `brand_and_site_type_detection.site_type_guess` if-chain | `SITE_TYPE_RULES_IN_PRIORITY_ORDER` |
| `commit_budget_planner.commit_priority` if-chain | `COMMIT_PRIORITY_RULES_IN_PRIORITY_ORDER` |
| `crawlability_check._state` | `robots_or_sitemap_file_presence_state` + `FILE_PRESENCE_STATE_RULES_IN_PRIORITY_ORDER` (NOT `site_wide_change_builder.served_state`: different rules, see its docstring) |
| `crawlability_check._dict` / `_list` / `_gaps` | `dict_or_empty` / `list_or_empty` / `exploration_gap_codes` |
| `crawlability_check.parse_robots_with_diagnostics`, `KNOWN_DIRECTIVES` | `technical_seo_checks/robots_txt_parsing.parse_robots_txt_with_diagnostics`, `KNOWN_DIRECTIVES` |
| `indexability_check.robots_rules` / `_rule_regex` / `robots_allows` | `robots_txt_parsing.allow_disallow_rules_for_user_agent` / `robots_pattern_regex` / `robots_txt_allows_path` |
| `cached_http_transport.JsonCache`, `JsonCache.from_env()` | `shared/workflow_support/json_file_cache.JsonFileCache`, `cached_http_transport.keyword_provider_cache_from_env()` |
| `article_publisher.PALETTES` / `wrap` / `illustration` | `new_article_generation/article_placeholder_illustration_renderer.PALETTES` / `wrap_words_to_lines` / `placeholder_illustration_svg` |
| `structured_data_check.assemble_json_ld_graph` (68 lines) | + `page_node_type_for()` + `site_level_nodes()` |
| `shared/workflow_support/utc_timestamp.utc_now` | `utc_now_iso_with_z_suffix` |
| `keyword_research/keyword_research_nodes/utc_timestamp.py` `utc_timestamp_iso` (module deleted) | `shared/workflow_support/utc_timestamp.utc_now_iso_with_offset` |
| `keyword_report_writer.cell`, `KeywordReportWriter.row` / `reasons` | `csv_cell_text`, `csv_row_values` / `rejection_reasons_for_csv` |
| `competitor_pattern_analyzer.share` / `med` | `truthy_fraction` / `rounded_median` |
| `article_rules.fresh` | `is_source_recent` |
| `onpage_report_writer.trimmed` / `counts` | `check_result_without_change_lists` / `count_by_field` |
| `content_quality_check.texts` | `page_copy_texts_or_paragraphs` |
| `ArticleValidator.unit` / `block` | `validate_text_unit` / `validate_block` |
| `SerpSource.fallback` / `top` | `web_search_fallback_results` / `top_search_results` |
| `competitor_research.domain`, `CompetitorResearch.page` | `shared/workflow_support/url_host_names.url_netloc_without_www`, `fetch_extracted_page` |
| `keyword_record_accessors.metric` / `demote` | `evidence_metric_value` / `demote_to_rejected` |
| `PageKeywordPlanBuilder.status` | `plan_completeness_status` |
| `content_writer.structured` | `model_with_json_schema_output` |
| `page_context_readers.bare_host` | `shared/workflow_support/url_host_names.host_without_www` |
| `page_link_records._lowercase_hostname_without_www` | `url_hostname_without_www_or_empty` (over `url_hostname_without_www`) |
| `keyword_research_nodes/load_node.py` `LoadNode` | `load_page_briefs_node.py` `LoadPageBriefsNode` |
| `keyword_research_nodes/map_node.py` `MapNode` | `keyword_to_page_mapping_node.py` `KeywordToPageMappingNode` |
| `keyword_research_nodes/write_node.py` `WriteNode` | `write_keyword_reports_node.py` `WriteKeywordReportsNode` |
| `keyword_research_nodes/generate_node.py` `GenerateNode` | `generate_keyword_candidates_node.py` `GenerateKeywordCandidatesNode` |
| `keyword_research_nodes/expand_node.py` `ExpandNode` | `expand_keyword_candidates_node.py` `ExpandKeywordCandidatesNode` |
| `keyword_research_nodes/enrich_node.py` `EnrichNode` | `enrich_keyword_metrics_node.py` `EnrichKeywordMetricsNode` |
| `keyword_research_nodes/judge_node.py` `JudgeNode` | `judge_keyword_candidates_node.py` `JudgeKeywordCandidatesNode` |
| `keyword_research_nodes/finish_node.py` `FinishNode` | `finish_page_loop_node.py` `FinishPageLoopNode` |
| inline `EnvironmentVerifier()` in `KeywordResearchWorkflow.run` | `KeywordResearchWorkflow(verifier=None)` |
| six node classes built inline in `SeoOptimizationWorkflow.build_graph` | `SeoOptimizationNodeFactory` (`NODES_IN_GRAPH_ORDER`), `SeoOptimizationWorkflow(node_factory_class=None)` |

Graph node `name` values (`'load'`, `'map'`, `'write'`, ...) are unchanged.

## Third audit fixes (agent U, 2026-11-07)

Paths relative to `src/seo_agents/`; `CE` = `codebase_exploration/`, `EIX` = `CE/source_code_analysis/source_parsing/element_index/`,
`RSE` = `CE/deprecated_llm_category_extractors/offline_react_extractor/react_source_evaluator/`. Behaviour identical
(old-vs-new equivalence on the test suite, the 19-site snapshot and targeted random inputs; see solid-module-review.md,
"Fifth pass"). None of the renamed names is a data-contract key (no JSON key, tool name, `name` attribute or string
lookup uses them).

| Old | New |
| --- | --- |
| `link_attributor.classify_href_by_own_hosts(href, resolved, page, own_hosts=())` if-chain | `classify_href_by_own_hosts(href, own_hosts=())` over `ATTRIBUTED_HREF_KIND_RULES_IN_PRIORITY_ORDER` (unresolved, shared `ACTION_SCHEME_RULE`, `FRAGMENT_RULE`, http(s) / `//` -> own host internal else absolute; no match -> internal); unused `resolved` / `page` dropped |
| `page_value_extraction._own_host_or_absolute` | `href_kind_rules.internal_if_own_host_else_absolute` (shared by both absolute-URL rules) |
| `js_metadata_literal_parser.js_literal` (node-type if-chain) | `metadata_literal_with_line_col` + `METADATA_LITERAL_BUILDER_BY_NODE_TYPE` (`NOT_A_LITERAL` -> `__expr__` fallback) |
| `script_literal_constants.literal_value` (node-type if-chain) | `constant_literal_with_spans_and_refs` + `CONSTANT_LITERAL_BUILDER_BY_NODE_TYPE`, `MAX_LITERAL_DEPTH` (kept apart from the metadata reader: byte spans, `__arr__`, `__ref__`, depth limit) |
| `JsxElementVisitor.visit` if/elif on node type; `IMPORT_NODE_TYPES`, `FUNCTION_COMPONENT_DECLARATION_TYPES` | `JsxElementVisitor.HANDLER_METHOD_BY_NODE_TYPE` (handlers return True when they visited the children) + `record_static_import_and_continue`; `visit_function_component(node, parent, scope)` |
| `JsxTsxParser(parser_cache=None)` with `JsxElementVisitor` built inline | `JsxTsxParser(parser_cache=None, visitor_class=None)` (default `JsxElementVisitor`) |
| `EIX/jsx_node_readers.py` | `EIX/jsx_node_reader.py` (`JsxNodeReader`) |
| `ReactSourceEvaluationEngine(repo, url='/')` building six collaborators inline | `ReactSourceEvaluationEngine(repo, url='/', *, module_loader_class=SourceModuleLoader, pattern_binder_class=PatternBinder, function_invoker_class=FunctionInvoker, expression_evaluator_class=ExpressionEvaluator, call_evaluator_class=CallExpressionEvaluator, jsx_element_evaluator_class=JsxElementEvaluator)` |
| `category_report_verification.execute_script`, `SCRIPT_WORKER` | `CE/deprecated_llm_category_extractors/sandboxed_script/extraction_script_sandbox_runner.py` (same names) |
| `category_report_verification.compact_index`, `ELEMENT_FIELDS` | `CE/deprecated_llm_category_extractors/sandboxed_script/compact_element_index_payload.py` (same names) |
| `element_index_builder.build_element_index` (63 lines) | same function calling `_parse_files` (`_parse_one_file`, `_is_indexed_data_file`), `_files_by_base_name`, `_run_resolution_passes`, `_assemble_element_index`; `DATA_FILE_SUFFIXES`, `TOOL_CONFIG_JSON`, `ELEMENT_INDEX_LIMITATIONS` |
| `RSE/composed_tree_inventory.collect` | `project_composed_tree_to_inventory` |
| `RSE/tree_sitter_node_access.text` | `node_source_text` |
| `evidence_bundle.refs` | `file_paths_in` (yields file path strings) |
| `keyword_record_accessors.judgment` | `first_non_empty_judge_answer` |
| `page_field_accessors.position` | `edit_location_sort_key` |
| `expected_page_preview_renderer.block` / `section` (and `ExpectedPagePreviewRenderer.block` / `.section`) | `render_block_html` / `render_section_html` |

## Modules (paths relative to `src/seo_agents/`)

| Old | New |
| --- | --- |
| `config/env_settings.py` | `shared/config/environment_settings.py` |
| `config/framework_head_recipes.py` | `shared/config/framework_head_tag_recipes.py` |
| `config/models.py` | `shared/config/llm_model_settings.py` |
| `config/prompts/prompt_files.py` | `shared/config/prompts/prompt_file_parser.py` |
| `config/prompts/system_prompts.py` | `shared/config/prompts/system_prompts.py` |
| `config/tool_mapping.py` | `shared/config/agent_tool_registry.py` |
| `errors/error_codes.py` | `shared/errors/exit_codes.py` |
| `errors/error_handler.py` | `shared/errors/error_reporting.py` |
| `errors/exceptions.py` | `shared/errors/exceptions.py` |
| `infrastructure/llm/call_errors.py` | `external_service_clients/openrouter_llm/model_call_retry.py` |
| `infrastructure/llm/chat_model_factory.py` | `external_service_clients/openrouter_llm/chat_model_factory.py` |
| `infrastructure/llm/json_parsing.py` | `external_service_clients/openrouter_llm/model_reply_json_parsing.py` |
| `infrastructure/llm/model_tiers.py` | `external_service_clients/openrouter_llm/model_tier_selection.py` |
| `infrastructure/llm/prompt_caching.py` | `external_service_clients/openrouter_llm/prompt_cache_and_json_schema.py` |
| `infrastructure/llm/skill_writer.py` | `external_service_clients/openrouter_llm/validated_skill_writer.py` |
| `infrastructure/llm/usage_tracking.py` | `external_service_clients/openrouter_llm/token_usage_tracking.py` |
| `infrastructure/seo_providers/dataforseo.py` | `external_service_clients/keyword_data_apis/dataforseo_client.py` |
| `infrastructure/seo_providers/google_ads.py` | `external_service_clients/keyword_data_apis/google_ads_keyword_planner_client.py` |
| `infrastructure/seo_providers/http_cache.py` | `external_service_clients/keyword_data_apis/cached_http_transport.py` |
| `infrastructure/seo_providers/questions.py` | `external_service_clients/keyword_data_apis/google_autocomplete_questions_client.py` |
| `infrastructure/seo_providers/search_console.py` | `external_service_clients/keyword_data_apis/google_search_console_client.py` |
| `infrastructure/seo_providers/trends.py` | `external_service_clients/keyword_data_apis/google_trends_client.py` |
| `infrastructure/typesafe/jev_client.py` | `external_service_clients/typesafe_jev/jev_decision_model_client.py` |
| `keyword_research/evidence/metrics_compute.py` | `keyword_research/keyword_data_collection/derived_keyword_metrics.py` |
| `keyword_research/evidence/research_toolkit.py` | `keyword_research/keyword_data_collection/keyword_data_aggregator.py` |
| `keyword_research/generation/business_profiler.py` | `keyword_research/keyword_candidate_generation/business_profiler.py` |
| `keyword_research/generation/candidate_validation.py` | `keyword_research/keyword_candidate_generation/candidate_validation.py` |
| `keyword_research/generation/keyword_generator.py` | `keyword_research/keyword_candidate_generation/llm_keyword_generator.py` |
| `keyword_research/generation/llm_writer.py` | `keyword_research/keyword_candidate_generation/keyword_skill_writer.py` |
| `keyword_research/judge/decision.py` | `keyword_research/keyword_evaluation/accept_reject_decision.py` |
| `keyword_research/judge/gates.py` | `keyword_research/keyword_evaluation/hard_rejection_gates.py` |
| `keyword_research/judge/jev_questions.py` | `keyword_research/keyword_evaluation/jev_question_catalog.py` |
| `keyword_research/judge/keyword_judge.py` | `keyword_research/keyword_evaluation/jev_keyword_judge.py` |
| `keyword_research/judge/scoring.py` | `keyword_research/keyword_evaluation/composite_keyword_score.py` |
| `keyword_research/keyword_research.py` | `keyword_research/keyword_research_workflow.py` |
| `keyword_research/keyword_text.py` | `keyword_research/keyword_text_normalization.py` |
| `keyword_research/mapping/keyword_mapper.py` | `keyword_research/keyword_page_assignment/keyword_to_page_assigner.py` |
| `keyword_research/output/keyword_output_writer.py` | `keyword_research/keyword_report_output/keyword_report_writer.py` |
| `keyword_research/page_selection.py` | `keyword_research/page_brief_selector.py` |
| `onpage/__main__.py` | `seo_optimization/__main__.py` |
| `onpage/changes/change_operations.py` | `seo_optimization/change_proposals/change_operations.py` |
| `onpage/changes/page_preview_renderer.py` | `seo_optimization/change_proposals/expected_page_preview_renderer.py` |
| `onpage/changes/site_level_builder.py` | `seo_optimization/change_proposals/site_wide_change_builder.py` |
| `onpage/checks/base_check.py` | `seo_optimization/seo_check_framework/base_seo_check.py` |
| `onpage/checks/check_helpers.py` | `seo_optimization/seo_check_framework/{check_result_shape,prior_check_result_readers,page_type_classification,page_context_readers,check_change_targets}.py` |
| `onpage/checks/checklist.py` | `seo_optimization/seo_check_framework/seo_check_factory.py` |
| `onpage/checks/on_page/accessibility_check.py` | `seo_optimization/on_page_seo_checks/link_accessibility_check.py` |
| `onpage/checks/on_page/content_quality_check.py` | `seo_optimization/on_page_seo_checks/content_quality_check.py` |
| `onpage/checks/on_page/eeat_advice_check.py` | `seo_optimization/on_page_seo_checks/eeat_advice_check.py` |
| `onpage/checks/on_page/fact_check_freshness_check.py` | `seo_optimization/quality_assurance_checks/fact_check_freshness_check.py` |
| `onpage/checks/on_page/head_hygiene_check.py` | `seo_optimization/on_page_seo_checks/head_hygiene_check.py` |
| `onpage/checks/on_page/heading_structure_check.py` | `seo_optimization/on_page_seo_checks/heading_structure_check.py` |
| `onpage/checks/on_page/keyword_plan_check.py` | `seo_optimization/on_page_seo_checks/keyword_placement_check.py` |
| `onpage/checks/on_page/media_links_check.py` | `seo_optimization/on_page_seo_checks/image_alt_and_internal_links_check.py` |
| `onpage/checks/on_page/page_plan_check.py` | `seo_optimization/on_page_seo_checks/page_plan_check.py` |
| `onpage/checks/on_page/search_intent_check.py` | `seo_optimization/on_page_seo_checks/search_intent_check.py` |
| `onpage/checks/on_page/social_meta_check.py` | `seo_optimization/on_page_seo_checks/social_meta_check.py` |
| `onpage/checks/qa_consolidation_check.py` | `seo_optimization/quality_assurance_checks/qa_consolidation_check.py` |
| `onpage/checks/technical/crawlability_check.py` | `seo_optimization/technical_seo_checks/crawlability_check.py` |
| `onpage/checks/technical/hreflang_i18n_check.py` | `seo_optimization/technical_seo_checks/hreflang_i18n_check.py` |
| `onpage/checks/technical/indexability_check.py` | `seo_optimization/technical_seo_checks/indexability_check.py` |
| `onpage/checks/technical/link_hygiene_check.py` | `seo_optimization/technical_seo_checks/link_hygiene_check.py` |
| `onpage/checks/technical/media_technical_check.py` | `seo_optimization/technical_seo_checks/media_technical_check.py` |
| `onpage/checks/technical/performance_check.py` | `seo_optimization/technical_seo_checks/performance_check.py` |
| `onpage/checks/technical/security_check.py` | `seo_optimization/technical_seo_checks/security_check.py` |
| `onpage/checks/technical/structured_data_check.py` | `seo_optimization/technical_seo_checks/structured_data_check.py` |
| `onpage/checks/technical/technical_check.py` | `seo_optimization/technical_seo_checks/page_technical_basics_check.py` |
| `onpage/content_studio/article_fact_check.py` | `seo_optimization/new_article_generation/article_fact_checker.py` |
| `onpage/content_studio/article_planner.py` | `seo_optimization/new_article_generation/article_planner.py` |
| `onpage/content_studio/article_publisher.py` | `seo_optimization/new_article_generation/article_publisher.py` |
| `onpage/content_studio/article_renderer.py` | `seo_optimization/new_article_generation/article_renderer.py` |
| `onpage/content_studio/article_rules.py` | `seo_optimization/new_article_generation/article_rules.py` |
| `onpage/content_studio/article_writer.py` | `seo_optimization/new_article_generation/article_writer.py` |
| `onpage/content_studio/competitor_analyzer.py` | `seo_optimization/new_article_generation/competitor_pattern_analyzer.py` |
| `onpage/content_studio/competitor_fetcher.py` | `seo_optimization/new_article_generation/competitor_fetcher.py` |
| `onpage/content_studio/competitor_research.py` | `seo_optimization/new_article_generation/competitor_research.py` |
| `onpage/content_studio/content_studio.py` | `seo_optimization/new_article_generation/article_generation_pipeline.py` |
| `onpage/content_studio/html_extractor.py` | `seo_optimization/new_article_generation/html_content_extractor.py` |
| `onpage/onpage_analysis.py` | `seo_optimization/seo_optimization_workflow.py` |
| `onpage/output/onpage_output_writer.py` | `seo_optimization/optimization_report_output/onpage_report_writer.py` |
| `onpage/output/pr_publisher.py` | `seo_optimization/optimization_report_output/onpage_reports_git_publisher.py` |
| `onpage/structured_data/schema_facts.py` | `seo_optimization/json_ld_structured_data/visible_page_facts/` (split by fact family, see above) |
| `onpage/structured_data/schema_nodes.py` | `seo_optimization/json_ld_structured_data/json_ld_node_builders.py` |
| `onpage/structured_data/schema_rules.py` | `seo_optimization/json_ld_structured_data/json_ld_validation_rules.py` (+ `json_ld_vocabulary.py`, `json_ld_property_checks.py`, `json_ld_type_rules.py`, see above) |
| `onpage/validation/content_policy.py` | `seo_optimization/content_validation/content_policy.py` |
| `onpage/validation/content_validators.py` | `seo_optimization/content_validation/content_validators.py` (Tool wrapper) + `{text_tokenization,answer_shape_checks,number_grounding,keyword_density,keyword_coverage_checks,link_and_anchor_checks,content_block_checks}.py` |
| `onpage/writer/content_writer.py` | `seo_optimization/llm_content_writer/content_writer.py` |
| `orchestrator.py` | `seo_pipeline/seo_pipeline_orchestrator.py` |
| `repo_analysis/__main__.py` | `codebase_exploration/__main__.py` |
| `repo_analysis/agents/base_agent.py` | `codebase_exploration/seo_signal_collectors/base_seo_signal_collector.py` |
| `repo_analysis/agents/codebase/code_exploration_agent.py` | `codebase_exploration/seo_signal_collectors/site_inventory_signals/project_profile_collector.py` |
| `repo_analysis/agents/codebase/keyword_extraction_agent.py` | `codebase_exploration/seo_signal_collectors/on_page_seo_signals/source_keyword_candidates_collector.py` |
| `repo_analysis/agents/codebase/page_inventory_agent.py` | `codebase_exploration/seo_signal_collectors/on_page_seo_signals/page_inventory_collector.py` |
| `repo_analysis/agents/codebase/route_discovery_agent.py` | `codebase_exploration/seo_signal_collectors/site_inventory_signals/route_collector.py` |
| `repo_analysis/agents/crawling_indexing/canonicals_redirects_agent.py` | `codebase_exploration/seo_signal_collectors/technical_seo_signals/canonicals_redirects_collector.py` |
| `repo_analysis/agents/crawling_indexing/hreflang_i18n_agent.py` | `codebase_exploration/seo_signal_collectors/technical_seo_signals/hreflang_i18n_collector.py` |
| `repo_analysis/agents/crawling_indexing/sitemap_robots_agent.py` | `codebase_exploration/seo_signal_collectors/technical_seo_signals/sitemap_robots_collector.py` |
| `repo_analysis/agents/entity_signals/ai_search_readiness_agent.py` | `codebase_exploration/seo_signal_collectors/technical_seo_signals/ai_search_readiness_collector.py` |
| `repo_analysis/agents/entity_signals/brand_entity_signals_agent.py` | `codebase_exploration/seo_signal_collectors/off_page_seo_signals/brand_entity_signals_collector.py` |
| `repo_analysis/agents/entity_signals/local_business_presence_agent.py` | `codebase_exploration/seo_signal_collectors/off_page_seo_signals/local_business_presence_collector.py` |
| `repo_analysis/agents/entity_signals/shareability_link_assets_agent.py` | `codebase_exploration/seo_signal_collectors/off_page_seo_signals/shareability_link_assets_collector.py` |
| `repo_analysis/agents/entity_signals/structured_data_agent.py` | `codebase_exploration/seo_signal_collectors/on_page_seo_signals/structured_data_collector.py` |
| `repo_analysis/agents/gap_workers/gap_answer_validation.py` | `codebase_exploration/llm_gap_resolution/gap_answer_validation.py` |
| `repo_analysis/agents/gap_workers/gap_result_applier.py` | `codebase_exploration/llm_gap_resolution/gap_result_applier.py` |
| `repo_analysis/agents/gap_workers/gap_task_builder.py` | `codebase_exploration/llm_gap_resolution/gap_task_builder.py` |
| `repo_analysis/agents/gap_workers/gap_task_prompts.py` | `codebase_exploration/llm_gap_resolution/gap_task_prompts.py` |
| `repo_analysis/agents/gap_workers/gap_task_solver.py` | `codebase_exploration/llm_gap_resolution/gap_task_solver.py` |
| `repo_analysis/agents/gap_workers/gap_worker_agent.py` | `codebase_exploration/llm_gap_resolution/llm_gap_resolver.py` |
| `repo_analysis/agents/gap_workers/route_adapter_learner.py` | `codebase_exploration/llm_gap_resolution/route_adapter_learner.py` |
| `repo_analysis/agents/legacy_llm_extractors/category_extractor_agent.py` | `codebase_exploration/deprecated_llm_category_extractors/llm_category_extractor.py` |
| `repo_analysis/agents/legacy_llm_extractors/cross_report_references.py` | `codebase_exploration/deprecated_llm_category_extractors/cross_report_references.py` |
| `repo_analysis/agents/legacy_llm_extractors/legacy_extraction_workflow.py` | `codebase_exploration/deprecated_llm_category_extractors/llm_category_extraction_workflow.py` |
| `repo_analysis/agents/legacy_llm_extractors/observation_verification.py` | `codebase_exploration/deprecated_llm_category_extractors/category_report_verification.py` |
| `repo_analysis/agents/legacy_llm_extractors/page_latency_check.py` | `codebase_exploration/deprecated_llm_category_extractors/page_latency_baseline.py` |
| `repo_analysis/agents/legacy_llm_extractors/prior_report_handoff.py` | `codebase_exploration/deprecated_llm_category_extractors/prior_report_handoff.py` |
| `repo_analysis/agents/legacy_llm_extractors/report_contracts.py` | `codebase_exploration/deprecated_llm_category_extractors/report_contracts.py` |
| `repo_analysis/agents/legacy_llm_extractors/repository_retrieval_tools.py` | `codebase_exploration/deprecated_llm_category_extractors/langchain_repository_tools.py` |
| `repo_analysis/agents/legacy_llm_extractors/sandboxed_script/script_policy.py` | `codebase_exploration/deprecated_llm_category_extractors/sandboxed_script/script_policy.py` |
| `repo_analysis/agents/legacy_llm_extractors/sandboxed_script/script_worker.py` | `codebase_exploration/deprecated_llm_category_extractors/sandboxed_script/script_worker.py` |
| `repo_analysis/agents/legacy_llm_extractors/static_mode/react_source_evaluator.py` | `codebase_exploration/deprecated_llm_category_extractors/offline_react_extractor/react_source_evaluator.py` |
| `repo_analysis/agents/legacy_llm_extractors/static_mode/static_inventory.py` | `codebase_exploration/deprecated_llm_category_extractors/offline_react_extractor/static_inventory.py` |
| `repo_analysis/agents/rendering_performance/client_diagnostics_agent.py` | `codebase_exploration/seo_signal_collectors/technical_seo_signals/client_rendering_hazards_collector.py` |
| `repo_analysis/agents/rendering_performance/mobile_parity_agent.py` | `codebase_exploration/seo_signal_collectors/technical_seo_signals/mobile_parity_collector.py` |
| `repo_analysis/agents/rendering_performance/performance_assets_agent.py` | `codebase_exploration/seo_signal_collectors/technical_seo_signals/performance_assets_collector.py` |
| `repo_analysis/agents/rendering_performance/rendering_strategy_agent.py` | `codebase_exploration/seo_signal_collectors/technical_seo_signals/rendering_strategy_collector.py` |
| `repo_analysis/agents/security/https_security_headers_agent.py` | `codebase_exploration/seo_signal_collectors/technical_seo_signals/https_security_headers_collector.py` |
| `repo_analysis/cli.py` | `codebase_exploration/exploration_command_line.py` |
| `repo_analysis/evidence/evidence_bundle.py` | `codebase_exploration/deprecated_llm_category_extractors/evidence_bundle/evidence_bundle.py` |
| `repo_analysis/evidence/inspect_evidence_cli.py` | `codebase_exploration/deprecated_llm_category_extractors/evidence_bundle/inspect_evidence_cli.py` |
| `repo_analysis/measurement/html_summary.py` | `codebase_exploration/live_site_measurement/html_summarizer.py` |
| `repo_analysis/measurement/lighthouse_audit.py` | `codebase_exploration/live_site_measurement/lighthouse_audit.py` |
| `repo_analysis/measurement/link_checker.py` | `codebase_exploration/live_site_measurement/link_checker.py` |
| `repo_analysis/measurement/page_renderer.py` | `codebase_exploration/live_site_measurement/page_renderer.py` |
| `repo_analysis/measurement/served_probes.py` | `codebase_exploration/live_site_measurement/live_site_probes.py` |
| `repo_analysis/measurement/site_server.py` | `codebase_exploration/live_site_measurement/site_builder_and_server.py` |
| `repo_analysis/output/exploration_writer.py` | `codebase_exploration/exploration_report_writers/exploration_writer.py` |
| `repo_analysis/output/schema_validation.py` | `codebase_exploration/exploration_report_writers/report_schema_validation.py` |
| `repo_analysis/output/site_model_writer.py` | `codebase_exploration/exploration_report_writers/site_model_writer.py` |
| `repo_analysis/repo_analysis.py` | `codebase_exploration/codebase_exploration_workflow.py` |
| `repo_analysis/repo_context/repo_context_builder.py` | `codebase_exploration/exploration_report_writers/repo_context_writer.py` |
| `repo_analysis/site_model/issue_ranking.py` | `codebase_exploration/site_model/issue_ranking.py` |
| `repo_analysis/site_model/site_model_builder.py` | `codebase_exploration/site_model/site_model_builder.py` |
| `repo_analysis/site_model/site_model_workflow.py` | `codebase_exploration/site_model/site_model_workflow.py` |
| `repo_analysis/site_model/source_lens.py` | `codebase_exploration/site_model/source_lens/` (package, see above) |
| `repo_analysis/site_model/url_manifest.py` | `codebase_exploration/site_model/url_manifest.py` |
| `repo_analysis/site_model/value_attribution.py` | `codebase_exploration/site_model/value_attribution/` (package, see above) |
| `repo_analysis/tools/content/asset_probe.py` | `codebase_exploration/source_code_analysis/page_content/asset_probe.py` |
| `repo_analysis/tools/content/keyword_extraction.py` | `codebase_exploration/source_code_analysis/page_content/keyword_extraction.py` |
| `repo_analysis/tools/content/page_inventory.py` | `codebase_exploration/source_code_analysis/page_content/page_inventory.py` |
| `repo_analysis/tools/content/robots_sitemap.py` | `codebase_exploration/source_code_analysis/page_content/robots_sitemap_parsing.py` |
| `repo_analysis/tools/http/http_probe.py` | `codebase_exploration/live_site_measurement/http_probe.py` |
| `repo_analysis/tools/http/initial_response.py` | `codebase_exploration/deprecated_llm_category_extractors/initial_response.py` |
| `repo_analysis/tools/http/runtime_observation.py` | `codebase_exploration/deprecated_llm_category_extractors/runtime_observer.py` |
| `repo_analysis/tools/parsing/element_index.py` | `codebase_exploration/source_code_analysis/source_parsing/element_index/` (package, see above) |
| `repo_analysis/tools/parsing/safe_xml_parser.py` | `codebase_exploration/source_code_analysis/source_parsing/safe_xml_parser.py` |
| `repo_analysis/tools/parsing/source_context.py` | `codebase_exploration/deprecated_llm_category_extractors/source_context.py` |
| `repo_analysis/tools/repository/framework_detection.py` | `codebase_exploration/source_code_analysis/repository_snapshot/framework_detection.py` |
| `repo_analysis/tools/repository/hosting_rules.py` | `codebase_exploration/source_code_analysis/repository_snapshot/hosting_config_parsing.py` |
| `repo_analysis/tools/repository/project_profile.py` | `codebase_exploration/source_code_analysis/repository_snapshot/project_profile.py` |
| `repo_analysis/tools/repository/repository_constants.py` | `codebase_exploration/source_code_analysis/repository_snapshot/repository_constants.py` |
| `repo_analysis/tools/repository/repository_snapshot.py` | `codebase_exploration/source_code_analysis/repository_snapshot/repository_snapshot.py` |
| `repo_analysis/tools/repository/source_index.py` | `codebase_exploration/source_code_analysis/repository_snapshot/source_index.py` |
| `repo_analysis/tools/routing/framework_route_adapters.py` | `codebase_exploration/source_code_analysis/route_discovery/framework_route_adapters/` (package, see above) |
| `repo_analysis/tools/routing/route_discovery.py` | `codebase_exploration/source_code_analysis/route_discovery/signal_profile_route_discovery.py` |
| `repo_analysis/tools/signal_profiles/signal_profile_runner.py` | `codebase_exploration/source_code_analysis/signal_profiles/signal_profile_runner.py` |
| `runtime/state_reducers.py` | `shared/workflow_support/langgraph_state_reducers.py` |
| `runtime/step_logger.py` | `shared/workflow_support/step_logger.py` |
| `sandbox/container_entrypoint.py` | `docker_sandbox/container_phase_entrypoint.py` |
| `sandbox/git/pull_request.py` | `report_publishing/github_pull_request_publisher.py` |
| `sandbox/git/repository_clone.py` | `docker_sandbox/git_repository_cloner.py` |
| `sandbox/host_pipeline.py` | `docker_sandbox/host_side_sandbox_runner.py` |
| `sandbox/report_bundle.py` | `report_publishing/report_bundle_writer.py` |
| `sandbox/runners/docker_sandbox.py` | `docker_sandbox/command_runners/docker_container_command_runner.py` |
| `sandbox/runners/local_runner.py` | `docker_sandbox/command_runners/local_shell_command_runner.py` |
| `site_reports/exploration_reports.py` | `exploration_report_reader/exploration_reports_loader.py` (+ `page_field_accessors.py`, `exploration_report_lookups.py`, `page_selection.py`, see above) |
| `site_reports/head_recipes.py` | `exploration_report_reader/head_tag_recipes.py` |
| `site_reports/page_context_builder.py` | `exploration_report_reader/page_context_builder.py` (+ seven sibling modules, see above) |
| `verification/environment_verifier.py` | `shared/precondition_verifiers/environment_verifier.py` |
| `verification/github_verifier.py` | `shared/precondition_verifiers/github_verifier.py` |
| `verification/input_verifier.py` | `shared/precondition_verifiers/input_verifier.py` |
