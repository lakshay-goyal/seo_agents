# SOLID module review (2026-11-06)

Every Python module in `src/seo_agents/` (482) was checked against the same list: Single responsibility (does one job
that its file name states), Open/Closed (families chosen by key go through a registry or factory), Liskov (subclasses
honour the base contract), Interface segregation, Dependency inversion (collaborators passed in through the
constructor or built by a factory), and naming. An AST scan flagged long functions, large classes, inline construction of
collaborators, long if/elif key dispatch, module-level mutable state and vague names; each flagged module was read and
either fixed (behaviour unchanged: full test suite + identical output on 19 fixture sites) or accepted with a reason.

| Area | Modules | OK | FIXED | ACCEPTED |
| --- | --- | --- | --- | --- |
| `codebase_exploration/` | 251 | 115 | 136 | 0 |
| everything else | 231 | 112 | 117 | 2 |
| **total** | **482** | **227** | **253** | **2** |

Inside codebase_exploration/ nothing is ACCEPTED any more: the second pass split the remaining long parsing functions
into named steps / ordered step chains, made every site-model stage tool a constructor parameter, and gave the
deprecated path the same treatment (see "Second pass" below). Outside codebase_exploration/ only the two static-method Tool wrapper classes the owner decided to
keep are ACCEPTED (change_operations, article_rules); every other module there was re-checked and is OK (already
compliant: injectable collaborators, a factory doing its job, a data table / contract) or FIXED (long linear functions
split into named steps called in the same order). The character / token scanners
and the process-wide caches that were accepted in the first pass are now classes (see "Scanners" and "Process-wide state"
below).

## SOLID review: src/seo_agents/codebase_exploration/

Scope: every .py module under `src/seo_agents/codebase_exploration/` (251 modules, 9 of them new in the scanner /
process-state pass). Method: an AST scan
(lines, classes/methods, functions > 60 lines, classes > 250 lines or > 15 methods, inline
collaborator construction, >= 4-branch if/elif key dispatch, mutable module globals, vague names), then each flagged
module was read and judged against S / O / L / I / D / naming. Behaviour unchanged: full test suite passes and the 19-site output snapshot is identical.

### Counts

| verdict | modules |
|---|---|
| OK | 115 |
| FIXED | 136 |
| ACCEPTED | 0 |
| total | 251 |

### Fixes in short

- Open/Closed (key dispatch -> explicit registry): MANIFEST_READERS_BY_FILE_NAME (project_profile.py),
  HEADER_READERS_BY_FILE_NAME (project_profile_collector.py), DEPENDENCY_NAME_READERS_BY_FILE_NAME (framework_detection.py),
  DECLARED_ROUTE_PARSERS (signal_profile_route_discovery.py), TEMPLATE_CANDIDATES_BY_REF_KIND (module_and_template_resolution.py,
  was a 20-branch elif), IMAGE_DIMENSION_READERS (asset_probe.py).
- Open/Closed (ordered if/elif rule chain -> ordered rule objects, Chain of Responsibility): each chain is now a tuple
  `<THING>_RULES_IN_PRIORITY_ORDER` of small frozen-dataclass rules (`name`, `matches`, `result` / `apply`) read by
  shared/workflow_support/ordered_rule_chain.first_matching_rule(); same order, first match wins, the old `else` stays
  at the call site. PREVIEW_SERVER_FLAG (6), EDIT_SCOPE (4), WORDPRESS_TEMPLATE (10), CATCH_ALL_REWRITE (5),
  FRAMEWORK_CONFIG_RENDERING (7), COMMENT_SYNTAX (5), HEAD_AND_MEDIA_TAG (7), HEAD_ELEMENT (5), SITEMAP_ELEMENT (4),
  RAILS_ROUTE_LINE (6); deprecated path: STATEMENT (4), PATTERN (4), BUILTIN_COMPONENT (5), CATEGORY_OBSERVATION (7),
  CATEGORY_INVENTORY (7), INDEX_QUERY (5), SOURCE_FILE (6). Equivalence: old (git index) and new implementations were run
  side by side on the test suite, the 19 fixture sites and targeted edge cases (every rule, overlaps and the default
  hit): 0 differences.
- Scanners (character / token state machines -> scanner classes whose methods are the named steps of the old loop),
  all moving one shared SourceTextCursor (source_code_analysis/source_text_scanning/, NEW package: position, current,
  advance, skip_string_literal, skip_line_comment, skip_block_comment): BalancedBracketScanner (index_after_matching_bracket,
  balanced_literal_text and the brace loops of the two maskers), StartTagEndScanner (edit_insertion_points.tag_end and
  route discovery _tag_end; their two differences are named flags), BracketBlockEndScanner (SourceIndex.block_end),
  JsObjectLiteralToJsonConverter (js_object_to_json), TemplateBraceMasker (mask_braces), RouteObjectTreeParser
  (parse_object_routes: one step per token kind, two named stacks), TemplateLoopDirectiveTracker
  (MarkupIndexer._scan_directives and its loops / blocks stacks) and JsxLiteralMarkupBuilder (deprecated literal_markup).
  Equivalence: every call of the new entry points also ran the old function (git index) and compared indices, output
  strings and exceptions - test suite, 19 fixture sites and ~2.5M generated edge-case calls (unterminated strings,
  trailing backslashes, nested / mixed brackets, template literals, comments, empty input, every start offset):
  0 differences. Still a plain loop: JsxElementVisitor.visit (Visitor dispatch: three branches may decline and fall
  through to the shared JSX-element / children step) and source_bracket_matching.top_level (one for loop, no jumps).
- Process-wide state (module globals -> one named class + one process-wide instance, same lifetime / locks / atexit
  hook): ChromiumRenderThreadPool + PROCESS_CHROMIUM_RENDER_POOL (page_renderer.py), TreeSitterParserCache +
  PROCESS_TREE_SITTER_PARSER_CACHE, InstalledDependencyDirectories + PROCESS_INSTALLED_DEPENDENCY_DIRECTORIES,
  ProviderAuthFailureLatch + PROCESS_PROVIDER_AUTH_FAILURE_LATCH (llm_gap_resolution/provider_auth_failure_latch.py, NEW).
  Injectable: PageRenderer(render_pool=), install_dependencies(installed_directories=), gap solve(auth_failure_latch=).
- Single Responsibility (long functions -> named steps): snapshot_repository -> SnapshotFileCapture + walk helpers;
  build_manifest -> _ManifestPages + note/fallback helpers; _page_summaries -> 3 named steps; asset_probe _dimensions -> one
  reader per image format.
- Dependency Inversion (constructor params with the same defaults): CodebaseExplorationWorkflow (snapshot_tool,
  repo_context_writer, site_model_builder), SiteModelWorkflow (stage_factory), BuildServeStage (site_server, page_renderer),
  MeasurePageStage (page_renderer), PageInventoryCollector / SourceKeywordCandidatesCollector / RouteCollector (their tool).
  PageRenderer (render_pool).
- Naming: modules crawl_url_helpers.py -> crawl_url_selection.py, file_route_helpers.py -> route_rows_and_file_routing.py,
  element_record_helpers.py -> element_record_building_blocks.py, syntax_tree_helpers.py -> tree_sitter_node_access.py
  (deprecated); symbols h -> short_content_hash, expr_info -> expression_facts, rel -> path_relative_to_repo,
  run -> run_in_process_group, data_content() -> data_file_prose_strings(), helper_blocks() -> json_ld_helper_call_blocks(),
  helper_lines -> called_definition_lines, data_groups -> route_parameter_collections, make_model -> create_chat_model_for_tier,
  ask -> ask_model_for_answer, finish -> attach_suggested_instances, target -> insertion_target,
  _Summary -> _RenderedHtmlSummaryParser. Result keys (`helper_blocks`, `data_content`) and every JSON key are unchanged.
- Outside the area (reference lines only): tests/test_skill_docs.py (file name list), tests/test_runtime_hardening.py
  (run_in_process_group), docs/refactoring/learning-layout-rename-map.md (4 renamed file names).

### Second pass: no ACCEPTED left (23 modules changed, all behaviour-identical)

- Dependency Inversion, site-model stages: every deterministic tool is a constructor parameter. AcquireStage
  (snapshot_tool, framework_detector, element_index_builder, route_discovery_tool, route_adapters), UrlManifestStage
  and AttributionStage (url_manifest_builder; attribution also source_lens, value_attributor_class), AssembleStage
  (exploration_writer). The default is a small property that imports and creates the tool on use, exactly as the old
  inline code did (graph import stays light). SiteModelStageFactory(stage_collaborators={node: {keyword: tool}}) passes
  injected tools in; tests/test_site_model_stage_injection.py shows it.
- Open/Closed, ordered step chains (first step that answers wins, a step returns None / NOT_HANDLED to pass, the old
  final fallback stays at the call site): EXPRESSION_RESOLVERS_IN_PRIORITY_ORDER (PageExpressionResolver.resolve_expr,
  11), HEAD_ADD_LOCATION_STEPS_IN_PRIORITY_ORDER (add_location, 12), CALL_STEPS_IN_PRIORITY_ORDER (deprecated
  CallExpressionEvaluator.call, 6); registry EVALUATORS_BY_NODE_TYPE (deprecated ExpressionEvaluator.evaluate: disjoint
  node-type sets, so a dict lookup is the old if-chain exactly).
- Single Responsibility, long functions -> named steps called in the same order: apply_metadata, extract_page,
  ServedValueAttributor._attribute_head, spa_routes (-> SpaRouterFileReader), probe_site, verify_edit, yaml_strings
  (-> YamlScalarLineScanner), analyze_rendering_strategy; deprecated build_evidence, observe_runtime, discover_app,
  collect (-> ComposedTreeInventoryVisitor), run_exploration_agent (-> ExtractionScriptChecker + helpers),
  LlmCategoryExtractionWorkflow.run (+ injected snapshot_tool, source_context_builder, evidence_bundle_builder,
  page_latency_baseline, runtime_observer).
- Still over 60 lines, by design: run_exploration_agent (102: the three-attempt loop shares messages / errors / rejected
  state), validate_observations (relationships / evidence closures share per-call caches), JsxElementEvaluator.evaluate_element
  (63), build_repo_context (72, mostly the repo_context.json literal). The giant parsing files were not split into
  modules; their long functions were split into steps inside the same file.
- Equivalence (old = each module's source saved before the change; new = the edited module): every changed entry point
  ran OLD and NEW on the same input and compared return value / exception, mutated arguments, callback call logs
  (record / replay for fetch / offer callbacks) and side effects (decider gaps, SourceIndex record ids). Test suite:
  0 differences in 2 647 calls; 19 fixture sites: 0 differences in 2 018 calls (+ snapshot IDENTICAL); targeted edge
  cases (random YAML, edits, metadata objects, fake fetch / fetcher responses, synthetic router files and React apps):
  0 differences in 96 216 calls. run_exploration_agent (its test fakes are stateful) was traced once with the old and
  once with the new function over the test suite: 51 calls, identical outcomes (two tests differ only in the order of
  the parallel graph branches). Caveat: ExpressionEvaluator.evaluate now uses two Python frames per nesting level, so
  an expression nested ~450 levels deep would hit the recursion limit sooner (deprecated offline path only).

### Third pass (independent audit)

Rows marked in the table below with the audit fixes (agent Q): gap result applier and JS string-method registries,
long evaluator / extractor / repo-context functions split into named steps, inline ElementIndexBuilder /
UrlManifestBuilder / category extractor construction moved to constructor parameters, the shared tree-sitter parser
cache injected, file != class renames (runtime_observer, framework_route_adapter_factory, html_summarizer,
element_value_source_resolver, element_record_fields, template_brace_masker) and the large route / inventory / comment /
built-root modules split into modules whose code moved as is.

### Fourth pass (independent audit, agent S)

Rows marked in the table below with agent S's audit fixes: route adapter registrations (RouteAdapterRegistration,
FrameworkRouteAdapterFactory.supports / create), factories injected instead of built inline (element index, data-file
extractors, site serving strategies, exploration attempt loop), new rule tuples (LANGUAGE_, SERVER_CONFIG_DIRECTIVE_,
SERVED_FILE_STATE_, EDIT_GROUNDING_, the shared href-kind rules), repository_constants split into snapshot_path_filters /
repository_path_resolution / legacy_report_file_names, and precise names for vague helpers.

### Fifth pass (third audit, agent U)

Rows marked `U:` in the table below: link_attributor's href ladder -> ATTRIBUTED_HREF_KIND_RULES_IN_PRIORITY_ORDER on the
shared href_kind_rules pieces (its unused `resolved` / `page` parameters removed); node-type registries for the two JS
literal readers (METADATA_LITERAL_BUILDER_BY_NODE_TYPE, CONSTANT_LITERAL_BUILDER_BY_NODE_TYPE: they differ - line/col and
plain lists vs byte spans, `__arr__`, `__ref__` and a depth limit - so both stay, with names that say so) and for
JsxElementVisitor.visit (HANDLER_METHOD_BY_NODE_TYPE: handlers return "handled", declined nodes reach the shared final
step); JsxTsxParser(visitor_class=...) and ReactSourceEvaluationEngine(..., <collaborator>_class=...) injection;
category_report_verification split into sandboxed_script/extraction_script_sandbox_runner.py and
compact_element_index_payload.py; build_element_index in four named steps; precise names for collect, refs, judgment,
position, text, block / section and jsx_node_readers.py. Old and new ran side by side (only the changed modules load as
old): pytest 5,693 calls, the 19-site snapshot 492 calls, 128,911 targeted / fuzzed inputs (hrefs x host sets, generated
metadata / JSX / constant sources through JsxTsxParser.parse, random snapshots through build_element_index, judge
verdicts, edit records, content blocks, report trees) over 16 entry points: 0 differences; 266/273 definitions of the
changed files AST-identical (the other 7 are the deliberate changes or rename-only, checked by diff).

### Per-module verdicts

| module (relative to src/seo_agents) | lines | verdict |
|---|---|---|
| codebase_exploration/__init__.py | 18 | OK (package docstring lists files in reading order) |
| codebase_exploration/__main__.py | 7 | OK (one job matching its file name; no flags) |
| codebase_exploration/codebase_exploration_workflow.py | 251 | FIXED (D: inline ElementIndexBuilder() -> element_index_builder constructor param, lazy default; 'agent N' progress text documented as the run-log contract, variables already collector*) |
| codebase_exploration/deprecated_llm_category_extractors/__init__.py | 23 | OK (U: docstring: verification vs sandbox split; docstring lists the two new modules) |
| codebase_exploration/deprecated_llm_category_extractors/category_report_verification.py | 447 | FIXED (U: S: sandboxed execution (execute_script, SCRIPT_WORKER) -> sandboxed_script/extraction_script_sandbox_runner.py, payload shaping (ELEMENT_FIELDS, compact_index) -> sandboxed_script/compact_element_index_payload.py; validation and verify_and_extract stay; earlier pass: S: validate_observations 99 lines with closure validators -> ContentSourceRelationshipValidator (json_documents cache), EvidenceLocationValidator (line_counts cache, ungrounded), _check_page_identity_and_coverage) |
| codebase_exploration/deprecated_llm_category_extractors/cross_report_references.py | 61 | FIXED (naming: brief -> truncate_until_json_fits) |
| codebase_exploration/deprecated_llm_category_extractors/evidence_bundle/__init__.py | 5 | OK (package docstring) |
| codebase_exploration/deprecated_llm_category_extractors/evidence_bundle/evidence_bundle.py | 272 | FIXED (U: naming: refs -> file_paths_in (yields file path strings); earlier pass: S: build_evidence 135 -> 38 lines of named steps: module_dependency_edges, base_hrefs_by_file, discover_concrete_url, is_concrete_route, page_evidence_record, record_link_occurrences, discover_sitemap_urls, mark_incoming_links, evidence_bundle_record (the bundle JSON literal); deprecated opt-in path) |
| codebase_exploration/deprecated_llm_category_extractors/evidence_bundle/inspect_evidence_cli.py | 48 | OK (deprecated, single job) |
| codebase_exploration/deprecated_llm_category_extractors/initial_response.py | 110 | FIXED (SRP: URL helpers moved to url_origin_resolution.py; keeps extract / reconcile + InitialResponseParser tool) |
| codebase_exploration/deprecated_llm_category_extractors/langchain_repository_tools/__init__.py | 8 | OK (package docstring) |
| codebase_exploration/deprecated_llm_category_extractors/langchain_repository_tools/model_regex_safety.py | 38 | OK (deprecated, single job) |
| codebase_exploration/deprecated_llm_category_extractors/langchain_repository_tools/repository_summary.py | 23 | OK (deprecated, single job) |
| codebase_exploration/deprecated_llm_category_extractors/langchain_repository_tools/repository_toolset.py | 503 | FIXED (O: query_index kind if/elif -> INDEX_QUERY_RULES_IN_PRIORITY_ORDER, 5 IndexQueryRule objects; unknown kind = the same error answer. ACCEPTED RepositoryToolset 26 methods = the LangChain tool surface the legacy agent sees; deprecated opt-in path (SEO_RUN_LLM_AGENTS=1)) |
| codebase_exploration/deprecated_llm_category_extractors/langchain_repository_tools/tool_output_budget.py | 48 | OK (deprecated, single job) |
| codebase_exploration/deprecated_llm_category_extractors/legacy_report_file_names.py | 15 | FIXED (NEW: REPORT_FILES moved from repository_constants; importers: report_contracts, llm_category_extractor, llm_category_extraction_workflow, cross_report_references, evidence_bundle, report_publishing/github_pull_request_publisher, 3 tests; no import-boundary rule forbids report_publishing -> CE deprecated, and it already imported report_contracts) |
| codebase_exploration/deprecated_llm_category_extractors/llm_category_extraction_workflow.py | 394 | FIXED (D: LlmCategoryExtractor(key) -> category_extractor_factory (default the class, passed to CategoryExtractionNode); inline ElementIndexBuilder() -> element_index_builder constructor param, lazy default) |
| codebase_exploration/deprecated_llm_category_extractors/llm_category_extractor.py | 454 | FIXED (U: imports execute_script / compact_index from sandboxed_script/; ExplorationAttemptLoop constructor params environment_verifier, input_verifier, script_checker_factory, toolset_factory, same defaults; run_exploration_agent kept as the patched entry; REPORT_FILES from legacy_report_file_names; earlier pass: S: run_exploration_agent 102 lines -> ExplorationAttemptLoop (constructor = input/budget checks + capture; build_agent, run_attempt, handle_missing_plan, verify_and_extract, handle_rejection, verified_result, extraction_failure); run_exploration_agent kept as the patched entry) |
| codebase_exploration/deprecated_llm_category_extractors/offline_react_extractor/__init__.py | 13 | OK (package docstring) |
| codebase_exploration/deprecated_llm_category_extractors/offline_react_extractor/category_inventory_fields.py | 70 | FIXED (NEW: CATEGORY_INVENTORY_RULES_IN_PRIORITY_ORDER + its _<category>_fields moved as is) |
| codebase_exploration/deprecated_llm_category_extractors/offline_react_extractor/jsx_import_resolution.py | 38 | FIXED (NEW: IMPORT, resolve_import_to_file_path, import_map moved as is) |
| codebase_exploration/deprecated_llm_category_extractors/offline_react_extractor/jsx_literal_markup_builder.py | 71 | FIXED (NEW: JsxLiteralMarkupBuilder = the old static_inventory.literal_markup loop as steps (_markup_region, _replace_expression) on a SourceTextCursor, braces matched by BalancedBracketScanner; deprecated opt-in path) |
| codebase_exploration/deprecated_llm_category_extractors/offline_react_extractor/jsx_page_inventory_parser.py | 113 | FIXED (NEW: PageParser -> JsxPageInventoryParser + jsx_literal_attributes; application_pages.py updated) |
| codebase_exploration/deprecated_llm_category_extractors/offline_react_extractor/media_asset_manifest.py | 32 | FIXED (NEW: asset_manifest moved as is) |
| codebase_exploration/deprecated_llm_category_extractors/offline_react_extractor/media_item_details.py | 37 | FIXED (NEW: media_details moved as is) |
| codebase_exploration/deprecated_llm_category_extractors/offline_react_extractor/react_source_evaluator/__init__.py | 20 | FIXED (U: docstring: renamed functions; docstring: tree_sitter_node_access.py) |
| codebase_exploration/deprecated_llm_category_extractors/offline_react_extractor/react_source_evaluator/application_pages.py | 50 | OK (U: caller of project_composed_tree_to_inventory; deprecated, single job) |
| codebase_exploration/deprecated_llm_category_extractors/offline_react_extractor/react_source_evaluator/call_expression_evaluator.py | 257 | FIXED (U: caller of node_source_text; O: 8-branch `method ==` chain in _string_or_list_method -> JS_STRING_LIST_METHODS_BY_NAME, one `_js_*` function per method; names are distinct so order is irrelevant; same try/except -> UNKNOWN) |
| codebase_exploration/deprecated_llm_category_extractors/offline_react_extractor/react_source_evaluator/composed_tree_inventory.py | 125 | FIXED (U: naming: collect -> project_composed_tree_to_inventory; earlier pass: S: collect 61 lines -> ComposedTreeInventoryVisitor (visit, open_landmark, record_element) + attach_section_headings; LANDMARK / MEDIA / FORM_CONTROL tag sets named; deprecated opt-in path) |
| codebase_exploration/deprecated_llm_category_extractors/offline_react_extractor/react_source_evaluator/evaluated_values.py | 69 | FIXED (naming: Unknown/Function/Element/Setter/Response/Promise -> UnknownEvaluatedValue/EvaluatedJsFunction/EvaluatedJsxElement/EvaluatedStateSetter/EvaluatedFetchResponse/EvaluatedJsPromise + docstrings; every evaluator module updated) |
| codebase_exploration/deprecated_llm_category_extractors/offline_react_extractor/react_source_evaluator/expression_evaluator.py | 172 | FIXED (U: caller of node_source_text; O: evaluate 101-line kind switch -> EVALUATORS_BY_NODE_TYPE registry (node type -> one _evaluate_<family> method; the node-type sets are disjoint, so a dict lookup is exactly the old if-chain); unlisted type = the same unsupported_expression gap; deprecated opt-in path) |
| codebase_exploration/deprecated_llm_category_extractors/offline_react_extractor/react_source_evaluator/function_invoker.py | 117 | FIXED (U: caller of node_source_text; O: statement-type if/elif -> STATEMENT_RULES_IN_PRIORITY_ORDER, 4 StatementRule objects; a rule returns CONTINUE_WITH_NEXT_STATEMENT or the function's return value; deprecated opt-in path (SEO_RUN_LLM_AGENTS=1)) |
| codebase_exploration/deprecated_llm_category_extractors/offline_react_extractor/react_source_evaluator/jsx_element_evaluator.py | 155 | FIXED (U: caller of node_source_text; S: evaluate_element 63 lines -> named steps _is_route_for_another_url, _evaluate_attributes, _record_click_state_changes, _evaluate_children, _render_component, _build_element) |
| codebase_exploration/deprecated_llm_category_extractors/offline_react_extractor/react_source_evaluator/pattern_binder.py | 98 | FIXED (U: caller of node_source_text; O: pattern-type if/elif -> PATTERN_RULES_IN_PRIORITY_ORDER, 4 PatternRule objects (identifier, default value, array, object); deprecated opt-in path (SEO_RUN_LLM_AGENTS=1)) |
| codebase_exploration/deprecated_llm_category_extractors/offline_react_extractor/react_source_evaluator/react_app_discovery.py | 177 | FIXED (U: caller of node_source_text; S: discover_app 82 -> 37 lines: pathname_dispatch_names, _collect_route_element_path, _collect_pathname_comparison, _collect_call_discoveries, _collect_fetched_links_matching_patterns, _public_json_file, json_link_values (was a nested generator); deprecated opt-in path) |
| codebase_exploration/deprecated_llm_category_extractors/offline_react_extractor/react_source_evaluator/react_source_evaluation_engine.py | 71 | FIXED (U: D: the six collaborators are keyword constructor parameters (module_loader_class ... jsx_element_evaluator_class), same defaults, same construction order) |
| codebase_exploration/deprecated_llm_category_extractors/offline_react_extractor/react_source_evaluator/source_module.py | 103 | OK (U: caller of node_source_text; builds its own tree-sitter Parser per source (third-party value); import line updated) |
| codebase_exploration/deprecated_llm_category_extractors/offline_react_extractor/react_source_evaluator/source_module_loader.py | 38 | OK (deprecated, single job) |
| codebase_exploration/deprecated_llm_category_extractors/offline_react_extractor/react_source_evaluator/tree_sitter_node_access.py | 20 | FIXED (U: naming: text -> node_source_text; earlier pass: renamed from syntax_tree_helpers.py) |
| codebase_exploration/deprecated_llm_category_extractors/offline_react_extractor/static_inventory.py | 133 | FIXED (S: 418-line module split; keeps parse_file, pages, page_identity, normalize_link, inventory) |
| codebase_exploration/deprecated_llm_category_extractors/offline_react_extractor/static_route_discovery.py | 68 | FIXED (NEW: routes, source_files moved as is) |
| codebase_exploration/deprecated_llm_category_extractors/page_latency_baseline.py | 19 | OK (deprecated, single job) |
| codebase_exploration/deprecated_llm_category_extractors/prior_report_handoff.py | 41 | OK (deprecated, single job) |
| codebase_exploration/deprecated_llm_category_extractors/report_contracts.py | 51 | OK (imports from the split repository_constants modules) |
| codebase_exploration/deprecated_llm_category_extractors/runtime_observer.py | 141 | FIXED (renamed from runtime_observation.py to match RuntimeObserver; tool key 'runtime_observation' kept) |
| codebase_exploration/deprecated_llm_category_extractors/sandboxed_script/__init__.py | 7 | OK (U: docstring lists the runner and payload modules; package docstring) |
| codebase_exploration/deprecated_llm_category_extractors/sandboxed_script/compact_element_index_payload.py | 34 | FIXED (NEW: U: ELEMENT_FIELDS + compact_index moved as is from category_report_verification) |
| codebase_exploration/deprecated_llm_category_extractors/sandboxed_script/extraction_script_sandbox_runner.py | 47 | FIXED (NEW: U: execute_script + SCRIPT_WORKER moved as is from category_report_verification (same worker path, same subprocess call)) |
| codebase_exploration/deprecated_llm_category_extractors/sandboxed_script/script_policy.py | 92 | OK (deprecated, single job) |
| codebase_exploration/deprecated_llm_category_extractors/sandboxed_script/script_worker.py | 139 | OK (handle_* = stdlib HTMLParser overrides) |
| codebase_exploration/deprecated_llm_category_extractors/source_context.py | 308 | FIXED (O: 6-branch file suffix / name if/elif in build_source_context -> SOURCE_FILE_RULES_IN_PRIORITY_ORDER, 6 SourceFileRule objects appending to SourceContextFindings; handle_* = stdlib HTMLParser overrides; deprecated opt-in path) |
| codebase_exploration/deprecated_llm_category_extractors/url_origin_resolution.py | 47 | FIXED (NEW: origin, is_route_pattern (was route_pattern), resolve_destination moved as is) |
| codebase_exploration/exploration_command_line.py | 31 | OK (CLI only) |
| codebase_exploration/exploration_report_writers/__init__.py | 10 | OK (package docstring) |
| codebase_exploration/exploration_report_writers/exploration_shards/__init__.py | 19 | FIXED (docstring: short_content_hash) |
| codebase_exploration/exploration_report_writers/exploration_shards/edit_evidence_snippets.py | 34 | FIXED (uses short_content_hash (was h)) |
| codebase_exploration/exploration_report_writers/exploration_shards/exploration_manifest.py | 43 | FIXED (naming: manifest -> build_manifest_shard) |
| codebase_exploration/exploration_report_writers/exploration_shards/exploration_shard_builder.py | 69 | OK (mixins per shard family; EditEvidenceSnippets is built from the input files (value object)) |
| codebase_exploration/exploration_report_writers/exploration_shards/exploration_shard_registry.py | 51 | OK (callers / docstring of the renamed JSON helpers) |
| codebase_exploration/exploration_report_writers/exploration_shards/head_metadata_shards.py | 75 | OK (`structured_data` method = the structured_data.json shard (domain term, scanner false positive)) |
| codebase_exploration/exploration_report_writers/exploration_shards/image_and_link_shards.py | 98 | FIXED (link_kind ladder -> LINK_KIND_RULES_IN_PRIORITY_ORDER (js-only, anchor/contact via the shared tests, internal); own-host fallback stays in link_kind; earlier pass: uses short_content_hash (was h)) |
| codebase_exploration/exploration_report_writers/exploration_shards/keyword_and_entity_shards.py | 82 | OK (one job matching its file name; no flags) |
| codebase_exploration/exploration_report_writers/exploration_shards/route_and_page_shards.py | 59 | OK (one job matching its file name; no flags) |
| codebase_exploration/exploration_report_writers/exploration_shards/shard_json_formatting.py | 64 | FIXED (naming: scrub -> strip_repository_root_paths, dumps -> compact_or_indented_json; earlier pass: naming: h() -> short_content_hash(); docstring realigned) |
| codebase_exploration/exploration_report_writers/exploration_shards/shard_reference_checks.py | 32 | OK (one job matching its file name; no flags) |
| codebase_exploration/exploration_report_writers/exploration_shards/site_level_shards.py | 54 | OK (callers / docstring of the renamed JSON helpers) |
| codebase_exploration/exploration_report_writers/exploration_writer.py | 109 | OK (callers / docstring of the renamed JSON helpers) |
| codebase_exploration/exploration_report_writers/repo_context_writer.py | 302 | FIXED (S: build_repo_context 72 lines -> _signal_results_by_collector, _collector_gaps, _truncated_signal_ids, _file_entries, _compact_references, _repository_section, _summary_section, HOW_TO_USE_REPO_CONTEXT; naming: variable agents -> collector_results; JSON keys 'agents' / 'agent' / 'agents_run' kept) |
| codebase_exploration/exploration_report_writers/report_schema_validation.py | 173 | OK (one job matching its file name; no flags) |
| codebase_exploration/exploration_report_writers/site_model_writer.py | 22 | OK (one job matching its file name; no flags) |
| codebase_exploration/live_site_measurement/__init__.py | 12 | OK (docstring) |
| codebase_exploration/live_site_measurement/html_summarizer.py | 355 | FIXED (naming: finalize -> derive_head_fields_from_meta_rows; earlier pass: renamed from rendered_html_summary.py to match HtmlSummarizer; tool key 'html_summary' kept) |
| codebase_exploration/live_site_measurement/http_probe.py | 109 | OK (NoRedirect = urllib handler override) |
| codebase_exploration/live_site_measurement/lighthouse_audit.py | 219 | OK (one job matching its file name; no flags) |
| codebase_exploration/live_site_measurement/link_checker.py | 126 | OK (one job matching its file name; no flags) |
| codebase_exploration/live_site_measurement/live_site_probes.py | 251 | FIXED (served_file_state ladder -> ServedFileStateRule + SERVED_FILE_STATE_RULES_IN_PRIORITY_ORDER; no match -> present; earlier pass: S: probe_site 61 -> 29 lines, one named step per probe in the same request order: _robots_txt_probe, _sitemap_xml_probe, _soft_404_probe, _trailing_slash_probe, _http_to_https_probe; the `fact` closure -> probe_fact(method, ...) + functools.partial) |
| codebase_exploration/live_site_measurement/page_renderer.py | 318 | OK (caller of derive_head_fields_from_meta_rows) |
| codebase_exploration/live_site_measurement/site_build_and_serve/__init__.py | 23 | FIXED (docstring: run_in_process_group) |
| codebase_exploration/live_site_measurement/site_build_and_serve/built_html_root_detection.py | 47 | FIXED (naming: unbuilt -> is_unbuilt_source_shell; earlier pass: NEW: html_root, unbuilt, spa_rewrite_configured moved as is) |
| codebase_exploration/live_site_measurement/site_build_and_serve/credential_free_environment.py | 74 | OK (one job matching its file name; no flags) |
| codebase_exploration/live_site_measurement/site_build_and_serve/dependency_installation.py | 73 | FIXED (uses run_in_process_group; module-level INSTALLED_DIRS set -> InstalledDependencyDirectories (contains / remember) with one PROCESS_INSTALLED_DEPENDENCY_DIRECTORIES; install_dependencies(..., installed_directories=None)) |
| codebase_exploration/live_site_measurement/site_build_and_serve/package_managers.py | 129 | OK (PackageManagerFactory registry already; "manager" hits are the domain term (scanner false positive)) |
| codebase_exploration/live_site_measurement/site_build_and_serve/preview_server.py | 129 | FIXED (O: preview_command regex priority if/elif -> PREVIEW_SERVER_FLAG_RULES_IN_PRIORITY_ORDER, 6 PreviewServerFlagRule objects (ordered rule chain (Chain of Responsibility, shared/workflow_support/ordered_rule_chain.first_matching_rule)); no rule = env-only (remix / nuxt / node)) |
| codebase_exploration/live_site_measurement/site_build_and_serve/repository_process_runner.py | 98 | FIXED (naming: run() -> run_in_process_group(); `stop_process_group` is the OS term (scanner false positive)) |
| codebase_exploration/live_site_measurement/site_build_and_serve/served_site.py | 33 | OK (one job matching its file name; no flags) |
| codebase_exploration/live_site_measurement/site_build_and_serve/site_builder_and_server.py | 63 | FIXED (SiteBuilderAndServer(strategy_factory=None) -> build_and_serve(..., strategy_factory=None); default SiteServingStrategyFactory()) |
| codebase_exploration/live_site_measurement/site_build_and_serve/site_serving_request.py | 52 | OK (one job matching its file name; no flags) |
| codebase_exploration/live_site_measurement/site_build_and_serve/site_serving_strategies.py | 124 | FIXED (uses run_in_process_group; strategies are an ordered family behind SiteServingStrategyFactory) |
| codebase_exploration/live_site_measurement/site_build_and_serve/site_serving_strategy_factory.py | 18 | OK (O: strategies in try order) |
| codebase_exploration/live_site_measurement/site_build_and_serve/source_location_instrumentation.py | 79 | OK (one job matching its file name; no flags) |
| codebase_exploration/live_site_measurement/site_build_and_serve/static_site_file_server.py | 78 | FIXED (S: html_root / unbuilt / spa_rewrite_configured moved out) |
| codebase_exploration/llm_gap_resolution/__init__.py | 13 | OK (package docstring) |
| codebase_exploration/llm_gap_resolution/gap_answer_validation.py | 163 | OK (O: VALIDATORS registry by task kind) |
| codebase_exploration/llm_gap_resolution/gap_result_applier.py | 124 | FIXED (O: 5-branch `task['task']` if-chain in apply() -> GAP_RESULT_APPLIERS_BY_TASK_KIND, one named `_apply_<kind>` per task kind; entry renamed apply_gap_answer_to_page (LlmGapResolver.apply + tests updated). gap_task_solver.attach_suggested_instances is a single guard, not a dispatch: kept) |
| codebase_exploration/llm_gap_resolution/gap_task_builder.py | 129 | FIXED (naming: helper_lines -> called_definition_lines, data_groups -> route_parameter_collections) |
| codebase_exploration/llm_gap_resolution/gap_task_prompts.py | 55 | OK (one job matching its file name; no flags) |
| codebase_exploration/llm_gap_resolution/gap_task_solver.py | 186 | FIXED (naming: majority -> majority_vote_per_enum_field; 2 tests updated; earlier pass: naming: make_model -> create_chat_model_for_tier, ask -> ask_model_for_answer, finish -> attach_suggested_instances; broken docstring (literal "\n") fixed; _AUTH_FAILED / _AUTH_REASON / reset_auth_failure -> ProviderAuthFailureLatch (provider_auth_failure_latch.py) with one PROCESS_PROVIDER_AUTH_FAILURE_LATCH; solve / solve_uncached take auth_failure_latch=None) |
| codebase_exploration/llm_gap_resolution/llm_gap_resolver.py | 54 | FIXED (calls apply_gap_answer_to_page; docstring names the registry) |
| codebase_exploration/llm_gap_resolution/provider_auth_failure_latch.py | 32 | FIXED (NEW: ProviderAuthFailureLatch (is_tripped / trip / reset over a threading.Event) with one PROCESS_PROVIDER_AUTH_FAILURE_LATCH, was gap_task_solver._AUTH_FAILED / _AUTH_REASON / reset_auth_failure) |
| codebase_exploration/llm_gap_resolution/route_adapter_learner.py | 85 | OK (one job matching its file name; no flags) |
| codebase_exploration/seo_signal_collectors/__init__.py | 13 | OK (package docstring) |
| codebase_exploration/seo_signal_collectors/base_seo_signal_collector.py | 35 | OK (L/I: small base contract (name, run); every subclass honours it) |
| codebase_exploration/seo_signal_collectors/off_page_seo_signals/__init__.py | 9 | OK (package docstring) |
| codebase_exploration/seo_signal_collectors/off_page_seo_signals/brand_entity_signals_collector.py | 70 | OK (one job matching its file name; no flags) |
| codebase_exploration/seo_signal_collectors/off_page_seo_signals/local_business_presence_collector.py | 62 | OK (one job matching its file name; no flags) |
| codebase_exploration/seo_signal_collectors/off_page_seo_signals/shareability_link_assets_collector.py | 21 | OK (one job matching its file name; no flags) |
| codebase_exploration/seo_signal_collectors/on_page_seo_signals/__init__.py | 9 | OK (package docstring) |
| codebase_exploration/seo_signal_collectors/on_page_seo_signals/page_inventory_collector.py | 20 | FIXED (D: PageInventoryTool now a constructor param `page_inventory_tool` (same default)) |
| codebase_exploration/seo_signal_collectors/on_page_seo_signals/source_keyword_candidates_collector.py | 20 | FIXED (D: KeywordExtractionTool now a constructor param `keyword_extraction_tool`) |
| codebase_exploration/seo_signal_collectors/on_page_seo_signals/structured_data_collector.py | 186 | FIXED (naming: helper_blocks() -> json_ld_helper_call_blocks() (result key `helper_blocks` unchanged: data contract); js_object_to_json -> JsObjectLiteralToJsonConverter, balanced_literal_text scans with BalancedBracketScanner (both in source_code_analysis/source_text_scanning/)) |
| codebase_exploration/seo_signal_collectors/seo_signal_collector_factory.py | 127 | OK (O: COLLECTOR_CLASSES_BY_SEO_CATEGORY + COLLECTOR_RUN_ORDER registries) |
| codebase_exploration/seo_signal_collectors/site_inventory_signals/__init__.py | 6 | OK (package docstring) |
| codebase_exploration/seo_signal_collectors/site_inventory_signals/project_profile_collector.py | 85 | FIXED (O: 4-branch file-name if/elif for response headers -> HEADER_READERS_BY_FILE_NAME registry + header_reader_for()) |
| codebase_exploration/seo_signal_collectors/site_inventory_signals/route_collector.py | 20 | FIXED (D: RouteDiscoveryTool now a constructor param `route_discovery_tool`) |
| codebase_exploration/seo_signal_collectors/technical_seo_signals/__init__.py | 12 | OK (package docstring) |
| codebase_exploration/seo_signal_collectors/technical_seo_signals/ai_search_readiness_collector.py | 72 | OK (one job matching its file name; no flags) |
| codebase_exploration/seo_signal_collectors/technical_seo_signals/canonicals_redirects_collector.py | 101 | OK (one job matching its file name; no flags) |
| codebase_exploration/seo_signal_collectors/technical_seo_signals/client_rendering_hazards_collector.py | 21 | OK (one job matching its file name; no flags) |
| codebase_exploration/seo_signal_collectors/technical_seo_signals/hreflang_i18n_collector.py | 140 | OK (one job matching its file name; no flags) |
| codebase_exploration/seo_signal_collectors/technical_seo_signals/https_security_headers_collector.py | 47 | OK (one job matching its file name; no flags) |
| codebase_exploration/seo_signal_collectors/technical_seo_signals/mobile_parity_collector.py | 39 | OK (one job matching its file name; no flags) |
| codebase_exploration/seo_signal_collectors/technical_seo_signals/performance_assets_collector.py | 74 | OK (one job matching its file name; no flags) |
| codebase_exploration/seo_signal_collectors/technical_seo_signals/rendering_strategy_collector.py | 236 | FIXED (O: _config_mode framework cascade -> FRAMEWORK_CONFIG_RENDERING_RULES_IN_PRIORITY_ORDER, 7 FrameworkConfigRenderingRule objects Next -> Nuxt -> SvelteKit -> Astro -> Gatsby -> Angular -> SPA shell, one named reader per framework. S: analyze_rendering_strategy 61 -> 38 lines + _route_rendering_modes (config -> layout -> page chain per route) and _attach_client_hazards) |
| codebase_exploration/seo_signal_collectors/technical_seo_signals/sitemap_robots_collector.py | 73 | OK (one job matching its file name; no flags) |
| codebase_exploration/site_model/__init__.py | 14 | OK (package docstring) |
| codebase_exploration/site_model/issue_ranking.py | 274 | FIXED (naming: issue -> issue_record) |
| codebase_exploration/site_model/site_model_assembly/__init__.py | 22 | OK (docstring) |
| codebase_exploration/site_model/site_model_assembly/attribution_gap_collection.py | 26 | OK (one job matching its file name; no flags) |
| codebase_exploration/site_model/site_model_assembly/edit_scope_annotation.py | 144 | FIXED (O: scope if/elif -> EDIT_SCOPE_RULES_IN_PRIORITY_ORDER, 4 EditScopeRule objects data -> shell -> template -> layout (template records template_n first); no rule = literal) |
| codebase_exploration/site_model/site_model_assembly/edit_verification.py | 177 | FIXED (verify_edit ladder -> EditGroundingCase (lazy lines) + EditGroundingRule + EDIT_GROUNDING_RULES_IN_PRIORITY_ORDER; no edit -> (None, None) guard, no match -> _verify_value_near_line; earlier pass: S: verify_edit 67 -> 34 lines: the grounding ladder's rungs are named steps _verify_insertion_point (`add` edits), _verify_computed_location, _verify_value_near_line, called in the old order) |
| codebase_exploration/site_model/site_model_assembly/eeat_candidates.py | 28 | FIXED (S: eeat_and_keyword_profiles.py split; eeat_candidates + TRUST_LINK) |
| codebase_exploration/site_model/site_model_assembly/hosting_detection.py | 26 | OK (one job matching its file name; no flags) |
| codebase_exploration/site_model/site_model_assembly/hreflang_matrix.py | 27 | OK (one job matching its file name; no flags) |
| codebase_exploration/site_model/site_model_assembly/keyword_profile.py | 22 | FIXED (NEW: keyword_profile + KEYWORD_PROFILE_STOPWORDS moved as is) |
| codebase_exploration/site_model/site_model_assembly/lighthouse_and_link_checks.py | 68 | OK (one job matching its file name; no flags) |
| codebase_exploration/site_model/site_model_assembly/link_graph.py | 27 | OK (one job matching its file name; no flags) |
| codebase_exploration/site_model/site_model_assembly/near_duplicate_detection.py | 36 | OK (one job matching its file name; no flags) |
| codebase_exploration/site_model/site_model_assembly/page_assembly.py | 69 | OK (one job matching its file name; no flags) |
| codebase_exploration/site_model/site_model_assembly/page_edit_pointers.py | 31 | OK (one job matching its file name; no flags) |
| codebase_exploration/site_model/site_model_assembly/site_facts_and_planning_index.py | 92 | OK (one job matching its file name; no flags) |
| codebase_exploration/site_model/site_model_assembly/site_model_validation.py | 71 | OK (one job matching its file name; no flags) |
| codebase_exploration/site_model/site_model_builder.py | 55 | OK (one job matching its file name; no flags) |
| codebase_exploration/site_model/site_model_settings.py | 36 | OK (one job matching its file name; no flags) |
| codebase_exploration/site_model/site_model_stages/__init__.py | 19 | FIXED (docstring: crawl_url_selection.py) |
| codebase_exploration/site_model/site_model_stages/acquire_stage.py | 93 | FIXED (D: snapshot_tool, framework_detector, element_index_builder, route_discovery_tool, route_adapters are constructor params; each default is a small property that imports and creates RepositorySnapshotTool / FrameworkDetector / ElementIndexBuilder / RouteDiscoveryTool / FrameworkRouteAdapters on use, as before (graph import stays light)) |
| codebase_exploration/site_model/site_model_stages/assemble_stage.py | 117 | FIXED (D: exploration_writer constructor param; default ExplorationWriter imported and created on use, as before) |
| codebase_exploration/site_model/site_model_stages/attribution_stage.py | 96 | FIXED (D: url_manifest_builder, source_lens, value_attributor_class constructor params (defaults UrlManifestBuilder, SourceLens created on use; ServedValueAttributor class instantiated per run with that run's source-lens context)) |
| codebase_exploration/site_model/site_model_stages/build_serve_stage.py | 54 | FIXED (D: two inline UrlManifestBuilder() -> url_manifest_builder constructor param + lazy property; registered in SiteModelStageFactory's tool comment) |
| codebase_exploration/site_model/site_model_stages/crawl_discovery_stage.py | 47 | OK (one job matching its file name; no flags) |
| codebase_exploration/site_model/site_model_stages/crawl_url_selection.py | 29 | FIXED (renamed from crawl_url_helpers.py (vague "helpers")) |
| codebase_exploration/site_model/site_model_stages/gap_suggested_instances.py | 46 | OK (one job matching its file name; no flags) |
| codebase_exploration/site_model/site_model_stages/llm_gap_resolution_stage.py | 15 | OK (one job matching its file name; no flags) |
| codebase_exploration/site_model/site_model_stages/measure_page_stage.py | 47 | FIXED (D: `page_renderer` constructor param (default PageRenderer, still created lazily: importing it registers the browser-pool atexit hook)) |
| codebase_exploration/site_model/site_model_stages/site_model_stage_factory.py | 61 | FIXED (O: STAGES_IN_RUN_ORDER registry; D: gap_resolver injectable, and `stage_collaborators` {node name: {keyword: tool}} passes injected tools into each stage's constructor) |
| codebase_exploration/site_model/site_model_stages/site_model_state.py | 41 | FIXED (naming: SiteState -> SiteModelState) |
| codebase_exploration/site_model/site_model_stages/url_manifest_stage.py | 40 | FIXED (D: url_manifest_builder constructor param; default UrlManifestBuilder imported and created on use, as before) |
| codebase_exploration/site_model/site_model_workflow.py | 175 | FIXED (import-time SITE_MODEL_STAGES used as default argument removed: build_site_graph / run_site_graph(stages=None) build one fresh stage set from SiteModelStageFactory. Stages and LlmGapResolver hold no per-run state (the gap result cache is on disk, module-level), so output is unchanged; tests/test_agent_tool_registry.py uses the factory) |
| codebase_exploration/site_model/source_lens/__init__.py | 15 | OK (package docstring) |
| codebase_exploration/site_model/source_lens/edit_insertion_points.py | 297 | FIXED (naming: target() -> insertion_target(); tag_end scans with StartTagEndScanner (no escapes, unclamped brace depth, 4000-char window). O: add_location 83-line stack if-chain -> HEAD_ADD_LOCATION_STEPS_IN_PRIORITY_ORDER, 12 steps (content front matter, Next app / pages, Remix, Gatsby, Nuxt, SvelteKit, Astro, CMS theme, template head block, document </head>, SPA after imports) over one HeadAddLocationRequest (scope_of, head_close_recipe); a step returns None to pass; the unresolved record stays at the call site) |
| codebase_exploration/site_model/source_lens/element_tree_queries.py | 35 | OK (one job matching its file name; no flags) |
| codebase_exploration/site_model/source_lens/head_field_extraction.py | 142 | FIXED (O: 5-branch element-tag if/elif in head_fields -> HEAD_ELEMENT_RULES_IN_PRIORITY_ORDER, 5 HeadElementRule objects (title, meta, link, html lang, JSON-LD script); the rest of head_fields (metadata APIs, title template, front matter) unchanged) |
| codebase_exploration/site_model/source_lens/js_metadata_literal_parser.py | 169 | FIXED (U: O: js_literal node-type if-chain -> METADATA_LITERAL_BUILDER_BY_NODE_TYPE (the three wrapper types share _unwrapped_first_child; a builder that declines returns NOT_A_LITERAL -> the shared __expr__ fallback); naming: js_literal -> metadata_literal_with_line_col (kept apart from constant_literal_with_spans_and_refs: line/col only, plain lists, no __ref__, no depth limit)) |
| codebase_exploration/site_model/source_lens/metadata_api_application.py | 138 | FIXED (S: apply_metadata 73 -> 27 lines of named steps in the old order: _apply_meta_array, _apply_bare_title_value, _apply_angular_meta_tag, _apply_title_field, _apply_flat_metadata_keys (FLAT_METADATA_KEY_TO_HEAD_FIELD table), canonical, _apply_social_groups, _apply_robots_object, nested meta) |
| codebase_exploration/site_model/source_lens/page_expression_resolver.py | 329 | FIXED (O: resolve_expr 81-line if-chain -> EXPRESSION_RESOLVERS_IN_PRIORITY_ORDER, 11 resolver methods (loop instances, data ref, i18n catalog, gettext msgid, ternary, template block, component prop, front-matter variable, CMS expression, static URL, imported asset); a resolver returns None to pass; the computed fallback stays in resolve_expr) |
| codebase_exploration/site_model/source_lens/page_value_extraction.py | 297 | FIXED (U: _own_host_or_absolute moved to href_kind_rules.internal_if_own_host_else_absolute (shared with link_attributor); earlier pass: classify_href_with_resources ladder -> SOURCE_HREF_KIND_RULES_IN_PRIORITY_ORDER (unresolved + shared action/fragment + own-host-or-absolute + resource; no match -> internal); earlier pass: S: extract_page 80 -> 39 lines: _page_elements_in_composition_order, _head_element_ids, _heading_records, _link_records, _image_records, _text_block_records, _branch_and_loop_limitations, called in the old per-element order) |
| codebase_exploration/site_model/source_lens/source_lens.py | 58 | OK (one job matching its file name; no flags) |
| codebase_exploration/site_model/source_lens/source_lens_context.py | 125 | OK (one job matching its file name; no flags) |
| codebase_exploration/site_model/source_lens/template_blocks.py | 33 | OK (import line updated (route_rows_and_file_routing)) |
| codebase_exploration/site_model/source_lens/value_field_records.py | 59 | OK (one job matching its file name; no flags) |
| codebase_exploration/site_model/url_manifest.py | 340 | FIXED (S: hosting catch-all rewrite parsing (CATCH_ALL_REWRITE_RULES_IN_PRIORITY_ORDER, catch_all_rewrites) moved as is to hosting_config_parsing.py; existing redirect_rules parsers produce different rows, so not reused) |
| codebase_exploration/site_model/value_attribution/__init__.py | 10 | OK (package docstring) |
| codebase_exploration/site_model/value_attribution/attribution_candidate_finder.py | 220 | OK (200-line class, 8 methods, one job (candidate search)) |
| codebase_exploration/site_model/value_attribution/attribution_decider.py | 85 | OK (one job matching its file name; no flags) |
| codebase_exploration/site_model/value_attribution/attribution_edit_records.py | 34 | OK (`data_kind` = edit kind of a data-file record (domain term)) |
| codebase_exploration/site_model/value_attribution/comparable_values.py | 27 | OK (one job matching its file name; no flags) |
| codebase_exploration/site_model/value_attribution/link_attributor.py | 154 | FIXED (U: O: classify_href_by_own_hosts if-chain -> ATTRIBUTED_HREF_KIND_RULES_IN_PRIORITY_ORDER (unresolved + shared ACTION_SCHEME_RULE / FRAGMENT_RULE + http(s)-or-protocol-relative -> internal_if_own_host_else_absolute; no match -> internal); its unused resolved / page parameters removed (one internal caller, updated)) |
| codebase_exploration/site_model/value_attribution/served_value_attributor.py | 279 | FIXED (D already done (finder/decider/link_attributor injectable). S: _attribute_head 70 -> 23 lines: the head_value closure -> _attribute_head_field, the og/twitter loop -> _attribute_social_group, served_hreflang_records, served_json_ld_records) |
| codebase_exploration/source_code_analysis/__init__.py | 12 | OK (package docstring) |
| codebase_exploration/source_code_analysis/page_content/__init__.py | 8 | OK (docstring) |
| codebase_exploration/source_code_analysis/page_content/asset_probe.py | 192 | FIXED (S/O: 68-line _dimensions if/elif over file signatures -> _png/_gif/_jpeg/_webp/_svg_dimensions + IMAGE_DIMENSION_READERS registry) |
| codebase_exploration/source_code_analysis/page_content/href_kind_rules.py | 82 | FIXED (U: + internal_if_own_host_else_absolute (moved from page_value_extraction); docstring lists the fourth classifier (link_attributor); earlier pass: NEW: shared href rules: HrefKindRule, ACTION_SCHEME_RULE, FRAGMENT_RULE, is_action/contact/fragment_href, href_kind()) |
| codebase_exploration/source_code_analysis/page_content/keyword_extraction.py | 143 | OK (one job matching its file name; no flags) |
| codebase_exploration/source_code_analysis/page_content/page_inventory.py | 343 | FIXED (classify_href_without_hosts ladder -> INVENTORY_HREF_KIND_RULES_IN_PRIORITY_ORDER (dynamic + shared action/fragment + absolute; no match -> internal); earlier pass: naming: data_content() -> data_file_prose_strings() (result key `data_content` unchanged)) |
| codebase_exploration/source_code_analysis/page_content/robots_sitemap_parsing.py | 103 | FIXED (O: 4-branch element-tag if/elif in parse_sitemap -> SITEMAP_ELEMENT_RULES_IN_PRIORITY_ORDER, 4 SitemapElementRule objects tallying into one dict) |
| codebase_exploration/source_code_analysis/repository_snapshot/__init__.py | 10 | OK (docstring) |
| codebase_exploration/source_code_analysis/repository_snapshot/framework_detection.py | 348 | FIXED (O: 5-branch manifest if/elif in _deps_from_manifests -> DEPENDENCY_NAME_READERS_BY_FILE_NAME) |
| codebase_exploration/source_code_analysis/repository_snapshot/hosting_config_parsing.py | 513 | FIXED (_server_config if/continue ladder -> ServerConfigDirectiveRule + SERVER_CONFIG_DIRECTIVE_RULES_IN_PRIORITY_ORDER (one named function per directive, nginx location carried through apply()); _js_config -> _next_style_redirect_and_rewrite_functions / _nuxt_route_rules / _astro_redirects / _gatsby_create_redirect_calls + JS_CONFIG_REDIRECT_PARSERS_IN_ORDER (every applicable parser runs, Next-style and Gatsby scans on every JS config as before); redirect_rules loops -> REDIRECT_PARSERS_BY_FILE_PATTERN (RedirectConfigFiles), same order; earlier pass: gains catch_all_rewrites + its rules, docstring section) |
| codebase_exploration/source_code_analysis/repository_snapshot/project_profile.py | 184 | FIXED (O: 6-branch manifest file-name if/elif -> MANIFEST_READERS_BY_FILE_NAME + manifest_reader_for() (readers share one signature; Gemfile / go.mod readers named)) |
| codebase_exploration/source_code_analysis/repository_snapshot/repository_path_resolution.py | 22 | FIXED (NEW: resolve_repo_path, path_relative_to_repo) |
| codebase_exploration/source_code_analysis/repository_snapshot/repository_snapshot.py | 317 | FIXED (S: snapshot_repository (121 lines with a 70-line nonlocal closure) -> class SnapshotFileCapture (capture / keep_public_env_hints / capture_asset / capture_source_text) + _excluded_file_reason, _is_hugo_site, _directory_walk_order, _walk_repository) |
| codebase_exploration/source_code_analysis/repository_snapshot/snapshot_path_filters.py | 15 | FIXED (NEW: SKIP_DIRS, TEXT_EXTS) |
| codebase_exploration/source_code_analysis/repository_snapshot/source_index.py | 212 | FIXED (block_end loop -> BracketBlockEndScanner (source_text_scanning/), OPENERS / CLOSERS moved with it; SourceIndex 11 methods, one job (line-addressable snapshot view)) |
| codebase_exploration/source_code_analysis/route_discovery/__init__.py | 11 | OK (package docstring) |
| codebase_exploration/source_code_analysis/route_discovery/framework_route_adapters/__init__.py | 25 | FIXED (docstring: route_rows_and_file_routing.py) |
| codebase_exploration/source_code_analysis/route_discovery/framework_route_adapters/cms_theme_adapters.py | 145 | FIXED (O: WordPress template-hierarchy if/elif -> WORDPRESS_TEMPLATE_RULES_IN_PRIORITY_ORDER, 10 WordPressTemplateRule objects, exact and prefix stems kept in priority order; no rule = no row) |
| codebase_exploration/source_code_analysis/route_discovery/framework_route_adapters/declared_spa_router_adapters.py | 219 | FIXED (D: SpaRouterFileReader parser_cache=None param, default PROCESS_TREE_SITTER_PARSER_CACHE) |
| codebase_exploration/source_code_analysis/route_discovery/framework_route_adapters/dynamic_route_instances.py | 143 | OK (callers of the renamed route_row_record / framework_marker_root_directories / blank_nested_bracket_contents) |
| codebase_exploration/source_code_analysis/route_discovery/framework_route_adapters/file_system_router_adapters.py | 101 | OK (callers of the renamed route_row_record / framework_marker_root_directories / blank_nested_bracket_contents) |
| codebase_exploration/source_code_analysis/route_discovery/framework_route_adapters/framework_route_adapter_factory.py | 193 | FIXED (registry values -> RouteAdapterRegistration(adapter, emits_data_link_instances) replacing the `adapter in {next_routes, ...}` identity whitelist (same 6 frameworks); FrameworkRouteAdapterFactory.supports/create/emits_data_link_instances; FrameworkRouteAdapters(adapter_factory=None) -> adapter_routes(files, fingerprint, adapter_factory=None) -> _sites/_site_rows: no inline factory, no direct registry reads; earlier pass: renamed from route_adapter_registry.py to match FrameworkRouteAdapterFactory; agent_tool_registry string + docs updated) |
| codebase_exploration/source_code_analysis/route_discovery/framework_route_adapters/page_front_matter.py | 91 | OK (one job matching its file name; no flags) |
| codebase_exploration/source_code_analysis/route_discovery/framework_route_adapters/route_constant_resolution.py | 90 | OK (callers of the renamed route_row_record / framework_marker_root_directories / blank_nested_bracket_contents) |
| codebase_exploration/source_code_analysis/route_discovery/framework_route_adapters/route_rows_and_file_routing.py | 81 | FIXED (naming: row -> route_row_record, roots -> framework_marker_root_directories; docstrings; earlier pass: renamed from file_route_helpers.py (vague "helpers")) |
| codebase_exploration/source_code_analysis/route_discovery/framework_route_adapters/router_less_spa_route_seeds.py | 121 | OK (callers of the renamed route_row_record / framework_marker_root_directories / blank_nested_bracket_contents) |
| codebase_exploration/source_code_analysis/route_discovery/framework_route_adapters/server_framework_adapters.py | 221 | OK (callers of the renamed route_row_record / framework_marker_root_directories / blank_nested_bracket_contents) |
| codebase_exploration/source_code_analysis/route_discovery/framework_route_adapters/source_bracket_matching.py | 39 | FIXED (naming: top_level -> blank_nested_bracket_contents; earlier pass: index_after_matching_bracket loop -> BalancedBracketScanner(skips_comments=True); the function stays as the entry point (15 callers); top_level is a one-pass for loop, no cursor jumps) |
| codebase_exploration/source_code_analysis/route_discovery/framework_route_adapters/static_site_generator_adapters.py | 176 | OK (callers of the renamed route_row_record / framework_marker_root_directories / blank_nested_bracket_contents) |
| codebase_exploration/source_code_analysis/route_discovery/route_declaration_parsers/__init__.py | 12 | FIXED (NEW: route_path_joining, jsx_route_parser, route_object_tree_parser, django_include_graph_parser, rails_route_dsl_parser, next_config_parser; code moved as is; server_framework_adapters.rails_routes imports from rails_route_dsl_parser) |
| codebase_exploration/source_code_analysis/route_discovery/route_declaration_parsers/django_include_graph_parser.py | 48 | FIXED (NEW: route_path_joining, jsx_route_parser, route_object_tree_parser, django_include_graph_parser, rails_route_dsl_parser, next_config_parser; code moved as is; server_framework_adapters.rails_routes imports from rails_route_dsl_parser) |
| codebase_exploration/source_code_analysis/route_discovery/route_declaration_parsers/jsx_route_parser.py | 37 | FIXED (NEW: route_path_joining, jsx_route_parser, route_object_tree_parser, django_include_graph_parser, rails_route_dsl_parser, next_config_parser; code moved as is; server_framework_adapters.rails_routes imports from rails_route_dsl_parser) |
| codebase_exploration/source_code_analysis/route_discovery/route_declaration_parsers/next_config_parser.py | 17 | FIXED (NEW: route_path_joining, jsx_route_parser, route_object_tree_parser, django_include_graph_parser, rails_route_dsl_parser, next_config_parser; code moved as is; server_framework_adapters.rails_routes imports from rails_route_dsl_parser) |
| codebase_exploration/source_code_analysis/route_discovery/route_declaration_parsers/rails_route_dsl_parser.py | 97 | FIXED (NEW: route_path_joining, jsx_route_parser, route_object_tree_parser, django_include_graph_parser, rails_route_dsl_parser, next_config_parser; code moved as is; server_framework_adapters.rails_routes imports from rails_route_dsl_parser) |
| codebase_exploration/source_code_analysis/route_discovery/route_declaration_parsers/route_object_tree_parser.py | 79 | FIXED (NEW: route_path_joining, jsx_route_parser, route_object_tree_parser, django_include_graph_parser, rails_route_dsl_parser, next_config_parser; code moved as is; server_framework_adapters.rails_routes imports from rails_route_dsl_parser) |
| codebase_exploration/source_code_analysis/route_discovery/route_declaration_parsers/route_path_joining.py | 12 | FIXED (NEW: route_path_joining, jsx_route_parser, route_object_tree_parser, django_include_graph_parser, rails_route_dsl_parser, next_config_parser; code moved as is; server_framework_adapters.rails_routes imports from rails_route_dsl_parser) |
| codebase_exploration/source_code_analysis/route_discovery/signal_profile_route_discovery.py | 227 | FIXED (S: 484 lines -> the structural parsers moved to route_declaration_parsers/; keeps conventions, DECLARED_ROUTE_PARSERS registry and the three phases; __all__ dropped) |
| codebase_exploration/source_code_analysis/signal_profiles/__init__.py | 7 | OK (package docstring) |
| codebase_exploration/source_code_analysis/signal_profiles/signal_profile_runner.py | 269 | FIXED (S: comment-syntax detection moved to source_comment_ranges.py) |
| codebase_exploration/source_code_analysis/signal_profiles/source_comment_ranges.py | 151 | FIXED (NEW: COMMENT_SYNTAX_RULES_IN_PRIORITY_ORDER, comment_ranges, in_comment moved as is) |
| codebase_exploration/source_code_analysis/source_parsing/__init__.py | 6 | OK (package docstring) |
| codebase_exploration/source_code_analysis/source_parsing/element_index/__init__.py | 33 | FIXED (U: docstring lists jsx_node_reader.py; docstring: element_record_building_blocks.py, expression_facts) |
| codebase_exploration/source_code_analysis/source_parsing/element_index/content_anchored_ids.py | 64 | OK (one job matching its file name; no flags) |
| codebase_exploration/source_code_analysis/source_parsing/element_index/data_file_indexer.py | 101 | FIXED (index_data_file(..., extractor_factory=None) instead of DataFileStringExtractorFactory() per call) |
| codebase_exploration/source_code_analysis/source_parsing/element_index/data_file_string_extractors.py | 282 | FIXED (S: yaml_strings line scanner -> YamlScalarLineScanner (strings, close_finished_blocks, list_item, mapping_entry, block_scalar_text); yaml_strings stays a generator (yield from); DataFileStringExtractorFactory registry already) |
| codebase_exploration/source_code_analysis/source_parsing/element_index/element_index_builder.py | 160 | FIXED (U: S: build_element_index 63 lines -> _parse_files (_parse_one_file, _is_indexed_data_file) / _files_by_base_name / _run_resolution_passes / _assemble_element_index, called in the old order; DATA_FILE_SUFFIXES, TOOL_CONFIG_JSON, ELEMENT_INDEX_LIMITATIONS named; earlier pass: ElementIndexBuilder(parser_factory=None, data_extractor_factory=None) -> build_element_index(snapshot, parser_factory, data_extractor_factory); factories built once per build instead of inline / per data file; parsers and extractors are still created per file by create()) |
| codebase_exploration/source_code_analysis/source_parsing/element_index/element_record_fields.py | 65 | FIXED (renamed from element_record_building_blocks.py; LineMap and section / heading inference split out) |
| codebase_exploration/source_code_analysis/source_parsing/element_index/element_section_and_heading_inference.py | 47 | FIXED (NEW: SEMANTIC_SECTION_TAGS, COMPONENT_SECTIONS, HEADING_COMPONENT_PROPS, section_for, heading_level) |
| codebase_exploration/source_code_analysis/source_parsing/element_index/element_value_source_resolver.py | 223 | FIXED (naming: navigate -> literal_value_at_token_path; earlier pass: renamed from same_file_data_flow.py; DataFlow -> ElementValueSourceResolver, apply_dataflow -> resolve_element_value_sources) |
| codebase_exploration/source_code_analysis/source_parsing/element_index/jsx_element_visitor.py | 171 | FIXED (U: O: visit if/elif dispatch -> HANDLER_METHOD_BY_NODE_TYPE (node type -> handler method that returns True when it visited the children; False / no handler -> the shared JSX-element-or-children step); record_static_import_and_continue, visit_function_component reads node.type, visit_ternary_expression returns True) |
| codebase_exploration/source_code_analysis/source_parsing/element_index/jsx_node_reader.py | 155 | FIXED (U: naming: file = class: jsx_node_readers.py -> jsx_node_reader.py (JsxNodeReader); earlier pass: uses expression_facts (was expr_info)) |
| codebase_exploration/source_code_analysis/source_parsing/element_index/jsx_tsx_parser.py | 62 | FIXED (U: D: JsxTsxParser(parser_cache=None, visitor_class=None): visitor class injectable, default JsxElementVisitor; earlier pass: D: parser_cache=None constructor param, default PROCESS_TREE_SITTER_PARSER_CACHE) |
| codebase_exploration/source_code_analysis/source_parsing/element_index/line_map.py | 23 | FIXED (NEW: LineMap + docstrings) |
| codebase_exploration/source_code_analysis/source_parsing/element_index/markdown_parser.py | 69 | OK (import line updated for a renamed module) |
| codebase_exploration/source_code_analysis/source_parsing/element_index/markup_indexer.py | 249 | FIXED (_scan_directives + the loops / blocks stacks + LOOP_OPEN / LOOP_CLOSE / GO_BLOCK_* / ERB_BLOCK_* -> TemplateLoopDirectiveTracker (template_loop_directive_tracker.py); uses expression_facts; MarkupIndexer is one HTMLParser subclass: handle_* are stdlib overrides; LineMap is built from the input text) |
| codebase_exploration/source_code_analysis/source_parsing/element_index/markup_language_parser.py | 63 | OK (one job matching its file name; uses TemplateBraceMasker) |
| codebase_exploration/source_code_analysis/source_parsing/element_index/module_and_template_resolution.py | 229 | FIXED (O: 20-branch `kind` if/elif in resolve_template -> TEMPLATE_CANDIDATES_BY_REF_KIND registry (named functions for the multi-line kinds)) |
| codebase_exploration/source_code_analysis/source_parsing/element_index/page_composition.py | 79 | OK (one job matching its file name; no flags) |
| codebase_exploration/source_code_analysis/source_parsing/element_index/script_literal_constants.py | 136 | FIXED (U: O: literal_value node-type if-chain -> CONSTANT_LITERAL_BUILDER_BY_NODE_TYPE (four wrapper types share _unwrapped_first_child; NOT_A_LITERAL -> shared __expr__ fallback); naming: literal_value -> constant_literal_with_spans_and_refs (byte spans, __arr__, __ref__, MAX_LITERAL_DEPTH 12)) |
| codebase_exploration/source_code_analysis/source_parsing/element_index/script_source_positions.py | 45 | OK (one job matching its file name; no flags) |
| codebase_exploration/source_code_analysis/source_parsing/element_index/shared_element_marking.py | 34 | OK (one job matching its file name; no flags) |
| codebase_exploration/source_code_analysis/source_parsing/element_index/source_file_parser_factory.py | 130 | FIXED (language_for if-chain -> LanguageRule + LANGUAGE_RULES_IN_PRIORITY_ORDER via first_matching_rule; MARKUP_LANGUAGE_BY_EXTENSION is the fallback) |
| codebase_exploration/source_code_analysis/source_parsing/element_index/template_brace_masker.py | 61 | FIXED (NEW: TemplateBraceMasker moved as is) |
| codebase_exploration/source_code_analysis/source_parsing/element_index/template_composition_refs.py | 51 | OK (one job matching its file name; no flags) |
| codebase_exploration/source_code_analysis/source_parsing/element_index/template_directive_masking.py | 44 | FIXED (file != class: TemplateBraceMasker split to template_brace_masker.py; directive mask() stays) |
| codebase_exploration/source_code_analysis/source_parsing/element_index/template_loop_directive_tracker.py | 106 | FIXED (NEW: TemplateLoopDirectiveTracker, was MarkupIndexer._scan_directives: _directive_events collects the four event kinds, scan applies them in source order through _open_loop / _close_loop / _open_block / _end_block) |
| codebase_exploration/source_code_analysis/source_parsing/element_index/tree_sitter_parser_cache.py | 28 | FIXED (module-level _PARSERS + tree_sitter_parser() -> TreeSitterParserCache.parser_for with one PROCESS_TREE_SITTER_PARSER_CACHE; 3 callers updated) |
| codebase_exploration/source_code_analysis/source_parsing/safe_xml_parser.py | 46 | OK (one job matching its file name; no flags) |
| codebase_exploration/source_code_analysis/source_text_scanning/__init__.py | 15 | OK (NEW: package docstring lists the scanners in reading order) |
| codebase_exploration/source_code_analysis/source_text_scanning/balanced_bracket_scanner.py | 53 | FIXED (NEW: BalancedBracketScanner - one class for the three string-aware bracket matchers (index_after_matching_bracket, balanced_literal_text, the brace loops of mask_braces / literal_markup); bracket set, end and comment skipping are constructor arguments) |
| codebase_exploration/source_code_analysis/source_text_scanning/bracket_block_end_scanner.py | 64 | FIXED (NEW: BracketBlockEndScanner - SourceIndex.block_end loop; the function-body continuation is _function_body_follows) |
| codebase_exploration/source_code_analysis/source_text_scanning/js_object_literal_to_json_converter.py | 107 | FIXED (NEW: JsObjectLiteralToJsonConverter - structured_data_collector.js_object_to_json, one step method per token kind; an expression raises RuntimeExpressionInLiteral internally -> None) |
| codebase_exploration/source_code_analysis/source_text_scanning/source_text_cursor.py | 71 | FIXED (NEW: SourceTextCursor - position / current / advance / jump_to / skip_string_literal / at_line_comment / skip_line_comment / skip_block_comment, the moves every scanning loop repeated inline) |
| codebase_exploration/source_code_analysis/source_text_scanning/start_tag_end_scanner.py | 46 | FIXED (NEW: StartTagEndScanner - the two start-tag scanners (edit_insertion_points.tag_end, route _tag_end); their two differences are named flags: backslash_escapes, brace_depth_floor_at_zero) |

## SOLID review: every module outside codebase_exploration/

Scope: 231 modules under src/seo_agents/ except codebase_exploration/. Method: AST scan
listing lines, classes/methods, functions > 60 lines, classes > 250
lines or > 15 methods, collaborators constructed inline, if/elif key dispatch >= 4 branches, module-level mutable
globals and vague names; every flagged module was then read and judged against S/O/L/I/D + naming.

### Summary

- Modules reviewed: 231 (every .py module outside codebase_exploration/ that exists after the fourth pass; the first
  pass added seo_optimization/new_article_generation/article_validator.py and shared/workflow_support/ordered_rule_chain.py)
- OK: 112   FIXED: 117   ACCEPTED: 2 (the two Tool wrapper classes kept by the owner: change_operations, article_rules)
- Long functions split into named steps (called in the original order): check_link_hygiene 137, check_structured_data 134,
  check_media_links 109, decide 93, check_technical 91, check_heading_structure 88, check_content_quality 81,
  check_media_technical 79, plan_changes 78, KeywordReportWriter.write; second pass: html_extractor.extract 67,
  check_page_plan 65 (inputs -> PagePlanInputs dataclass), check_fact_check 63, hreflang_findings 63, check_intent 62
  (validator closure -> validate_search_intent_answer), canonical_findings 62, site_file_changes 61,
  robots_meta_and_header_findings 58, robots_txt_policy_findings 53; page_context_builder's preparation lookups.
- Registry: ArticleValidator block-tag dispatch -> BLOCK_VALIDATOR_BY_TAG.
- Ordered rule chains (Chain of Responsibility, shared/workflow_support/ordered_rule_chain.py, new): content_validators
  check_block -> BLOCK_SHAPE_RULES_IN_PRIORITY_ORDER (4; the shared text-block check is the final default),
  head_hygiene_check px_width -> CHARACTER_WIDTH_RULES_IN_PRIORITY_ORDER (4; default width 540), html_extractor
  handle_starttag -> START_TAG_RECORD_RULES_IN_PRIORITY_ORDER (6). Old and new run side by side: 0 differences.
  Not converted: page_field_accessors.flatten_strings (structural recursion over JSON value types, not a priority list).
- Third audit (agent U, rows marked `U:`): precise names first_non_empty_judge_answer (was judgment),
  edit_location_sort_key (was position), render_block_html / render_section_html (were block / section) and their
  callers; behaviour checked old-vs-new together with the codebase_exploration fixes (0 differences).
- Dependency Inversion: SEO optimization workflow nodes, RepositoryDependencyInstaller, ArticleWriter, LlmKeywordGenerator,
  DuckDuckGoWebSearch take their collaborators through the constructor (same defaults); env reads moved out of node
  __call__ into node constructors.
- Global state: the token usage tally is a TokenUsageLedger object instead of a bare module dict.
- Renames: ArticleGenerationPipeline.one -> write_one_article, qa_data -> qa_check_data, model_info -> model_tiers_and_usage.
- Not changed by design: output, check name/skill, JSON keys, env vars, log text, prompts; Tool wrapper classes kept.
- Verified: full test suite passes, 19-site output snapshot identical, end-to-end keyword research output byte-identical.

Second pass (no ACCEPTED left outside codebase_exploration/ except the owner's Tool wrapper classes): the 60-67 line
functions above were split; the modules accepted because they already complied (injectable collaborators, factories, data
tables / contracts, small accessors, the flat orchestrator) were re-read one by one and reclassified OK with the reason.
build_page_context stays one function: after its lookups it is the single ctx dict literal (the page-context contract).
Equivalence of every changed function: old (git index) and new ran side by side on the test suite, the 19 fixture sites
and ~30k targeted / fuzzed inputs (fuzzed ctx copies for the technical checks and fact_check, generated contexts for
site_file_changes, generated HTML for extract, 40 on-page workflow runs with a fuzzing fake model for the intent and
page-plan validators, every ArticleWriter attempts case): 0 differences.

Third pass (independent audit, 22 findings, all fixed behaviour-identically):
- Rule chains / registries: tag registries BLOCK_MARKDOWN_RENDERER_BY_TAG (article_renderer.block_md),
  BLOCK_HTML_RENDERER_BY_TAG (expected_page_preview_renderer.render_block_html, was block), BLOCK_TEXTS_READER_BY_TAG +
  BLOCK_SHAPE_CHECK_BY_TAG (content_block_checks); rule tuples SITE_PAGE_TYPE_, SERP_PAGE_TYPE_, PAGE_TYPE_,
  ERROR_CLASSIFICATION_, FILTER_STAGE_, EDIT_SCOPE_, SERVED_STATE_, CANDIDATE_ (17 guards -> CandidateRule list) and
  SCHEMA_PAGE_KIND_RULES_IN_PRIORITY_ORDER.
- Splits: check_structured_data -> assemble_json_ld_graph() + validation_summary(); cached_http_transport ->
  provider_env_settings / google_oauth_token_refresher / shared/workflow_support/utc_timestamp; check_result_helpers ->
  check_result_shape / prior_check_result_readers / page_type_classification / page_context_readers /
  check_change_targets; content_validators -> 7 concern modules (the ContentValidators Tool wrapper stays and
  delegates); keyword_research/contracts.py -> keyword_domain_models / keyword_research_protocols /
  keyword_report_metadata_types (no re-export, every importer updated).
- Constructor injection: KeywordToPageAssigner(cannibalization_resolver), KeywordResearchWorkflow(site_accepted_keywords,
  node_factory_class), JevDecisionModelClient(payload_log), DataForSEO / Google Ads / Search Console clients (verifier),
  ChatModelFactory(verifier, usage_tracker_factory); EnvironmentVerifier is stateless, so one instance per object
  behaves exactly like one per call.
- Naming: provider_response_readers, keyword_record_accessors, html_content_extractor (+ _ArticleHtmlParser),
  competitor_pattern_analyzer, agent_model_settings (AgentModelSettings); require_json_keys, require_numbers_grounded,
  extract_numbers, token_jaccard_similar, field_value / field_edit_reference / head_field, numbered_page_facts,
  check_result, qa_check_result_data, run_git_command, JsonLdIssueCollector, _noul_answer,
  CODEBASE_EXPLORATION_PACKAGE / KEYWORD_RESEARCH_PACKAGE. host_side_sandbox_runner.py already defines
  HostSideSandboxRunner (no change).
- Equivalence: old sources copied before the first edit ran side by side with the new code (old modules import the old
  copies of every changed module): pytest + 19-site snapshot (1,057 calls) and 75k targeted / fuzzed inputs over the 14
  converted functions: 0 differences; 395/395 moved or renamed definitions are AST-identical; snapshot IDENTICAL.

Fourth pass (independent audit, agent T, 14 findings, all fixed behaviour-identically):
- Decision tables as row tuples: QA checklist -> CHECKLIST_ITEMS (ChecklistItem: name, is_met_before, after_fields,
  after_outcome); keyword accept/reject -> REJECT_ROWS (R1-R10) / REVIEW_ROWS (V1-V4), every matching row collected
  in table order; run_gates -> HARD_GATES (8 gate functions over GateInputs).
- Rule tuples (first_matching_rule): RECIPE_KEY_, HOSTING_ (header table + config-file table), ALT_QUALITY_,
  SITE_TYPE_, COMMIT_PRIORITY_ and FILE_PRESENCE_STATE_RULES_IN_PRIORITY_ORDER. crawlability_check's file state reader
  looks like site_wide_change_builder.served_state but answers differently (any explicit string, no 'redirect' /
  'error' / 'present' from the status), so it is NOT merged: it is renamed robots_or_sitemap_file_presence_state and
  its docstring states the difference.
- Moves: hosting detection -> exploration_report_reader/hosting_platform_detection.py, per-host config tables ->
  hosting_config_locations.py; both robots.txt parsers -> technical_seo_checks/robots_txt_parsing.py (kept as two
  functions: they group User-agent lines differently); JsonCache -> shared/workflow_support/json_file_cache.JsonFileCache;
  the article SVG card -> article_placeholder_illustration_renderer.py; assemble_json_ld_graph -> + page_node_type_for()
  + site_level_nodes(); one shared utc_timestamp.py with utc_now_iso_with_z_suffix / utc_now_iso_with_offset (the
  keyword_research_nodes copy deleted); the duplicated www-stripping code -> shared/workflow_support/url_host_names.py
  (host_without_www, url_netloc_without_www, url_hostname_without_www); readers with different rules keep their own
  precise names (keyword_text_normalization.host_without_www_or_none returns None for an empty host and drops user info /
  port; url_hostname_without_www_or_empty swallows unparsable URLs).
- Constructor injection: KeywordResearchWorkflow(verifier=None); SeoOptimizationWorkflow(node_factory_class=None) with
  SeoOptimizationNodeFactory (NODES_IN_GRAPH_ORDER, one SeoCheckNode per check; nodes still built when the graph is).
- Naming: keyword_research_nodes LoadPageBriefsNode, KeywordToPageMappingNode, WriteKeywordReportsNode,
  GenerateKeywordCandidatesNode, ExpandKeywordCandidatesNode, EnrichKeywordMetricsNode, JudgeKeywordCandidatesNode,
  FinishPageLoopNode (files renamed to match; graph `name` values unchanged); csv_cell_text, csv_row_values,
  rejection_reasons_for_csv, truthy_fraction, rounded_median, wrap_words_to_lines, is_source_recent, dict_or_empty /
  list_or_empty / exploration_gap_codes, change_state_for_fields, check_result_without_change_lists, count_by_field,
  page_copy_texts_or_paragraphs, validate_text_unit / validate_block, web_search_fallback_results / top_search_results,
  fetch_extracted_page, evidence_metric_value, demote_to_rejected, plan_completeness_status,
  model_with_json_schema_output (string keys untouched).
- Equivalence: every changed module copied before its first edit; old and new ran side by side (old modules import the
  old copies): pytest (3,279 calls), the 19-site snapshot (603 calls) and 117,259 targeted / fuzzed inputs (robots.txt
  bodies, hosting facts, fingerprints, URLs, images, served entries, SVG cards, perturbed page contexts through the
  whole crawlability / indexability / structured-data / QA checks) over 37 functions: 0 differences; 544/549
  moved / renamed definitions AST-identical (the other 5 checked by diff: renames only); snapshot IDENTICAL; keyword
  research golden output identical.

### Per module

| module (src/seo_agents/...) | lines | verdict |
| --- | ---: | --- |
| __init__.py | 10 | OK |
| docker_sandbox/__init__.py | 15 | OK |
| docker_sandbox/command_runners/__init__.py | 10 | OK |
| docker_sandbox/command_runners/command_result.py | 14 | OK |
| docker_sandbox/command_runners/command_runner.py | 29 | OK |
| docker_sandbox/command_runners/command_runner_factory.py | 41 | OK |
| docker_sandbox/command_runners/docker_container_command_runner.py | 166 | OK |
| docker_sandbox/command_runners/local_shell_command_runner.py | 28 | OK |
| docker_sandbox/container_phase_entrypoint.py | 105 | OK |
| docker_sandbox/container_runtime_provisioner.py | 85 | OK |
| docker_sandbox/git_repository_cloner.py | 63 | OK |
| docker_sandbox/host_side_sandbox_runner.py | 101 | OK (naming re-checked: HostSideSandboxRunner exists in this file and matches its name; nothing to change) |
| docker_sandbox/repository_dependency_installer.py | 32 | FIXED (DIP: snapshot_tool / framework_detector / site_builder constructor parameters; defaults still imported lazily (default_collaborators())) |
| exploration_report_reader/__init__.py | 24 | FIXED (docstring lists hosting_platform_detection.py and hosting_config_locations.py) |
| exploration_report_reader/brand_and_site_type_detection.py | 100 | FIXED (O: site_type_guess if-chain -> SITE_TYPE_RULES_IN_PRIORITY_ORDER) |
| exploration_report_reader/canonical_origin.py | 79 | OK |
| exploration_report_reader/exploration_report_lookups.py | 116 | OK |
| exploration_report_reader/exploration_reports_loader.py | 96 | OK |
| exploration_report_reader/head_tag_recipes.py | 171 | FIXED (O: recipe_key if-chain -> RECIPE_KEY_RULES_IN_PRIORITY_ORDER over StackSignals; S: hosting detection and the per-host config tables moved to hosting_platform_detection.py / hosting_config_locations.py) |
| exploration_report_reader/heading_and_section_records.py | 29 | OK |
| exploration_report_reader/hosting_config_locations.py | 44 | FIXED (NEW: REDIRECT_CONFIG_LOCATION_BY_HOSTING / SOFT_404_FIX_LOCATION_BY_HOSTING / RESPONSE_HEADER_CONFIG_LOCATION_BY_HOSTING + response_header_config_location (were REDIRECT_WHERE / SOFT_404_WHERE / HEADERS_WHERE / headers_where), moved as is) |
| exploration_report_reader/hosting_platform_detection.py | 83 | FIXED (NEW: detect_hosting_platform (was head_tag_recipes.hosting): explicit fact, then HOSTING_RULES_IN_PRIORITY_ORDER built from the response-header table HOSTING_RESPONSE_HEADER_SIGNS and the config-file table HOSTING_CONFIG_FILE_PATTERNS) |
| exploration_report_reader/keyword_plan_normalizer.py | 54 | OK |
| exploration_report_reader/page_brief_and_facts.py | 34 | FIXED (naming: facts -> numbered_page_facts) |
| exploration_report_reader/page_context_builder.py | 163 | FIXED (hosting via hosting_platform_detection.detect_hosting_platform; earlier pass: S: the preparation lookups are named steps - framework_fingerprint, repository_file_paths, other_page_titles, other_page_descriptions, SITE_FACT_KEYS. build_page_context (95 -> 89 lines) is now ~20 lines of lookups + the one ctx dict literal, kept whole on purpose: it is the page-context contract every check reads, one key per line) |
| exploration_report_reader/page_field_accessors.py | 206 | FIXED (U: naming: position -> edit_location_sort_key; earlier pass: naming: value / reference / head -> field_value / field_edit_reference / head_field) |
| exploration_report_reader/page_link_records.py | 59 | FIXED (naming: _lowercase_hostname_without_www -> url_hostname_without_www_or_empty, over the shared url_hostname_without_www) |
| exploration_report_reader/page_selection.py | 16 | OK |
| exploration_report_reader/site_page_status_map.py | 56 | OK |
| external_service_clients/__init__.py | 10 | OK |
| external_service_clients/keyword_data_apis/__init__.py | 13 | FIXED (docstring: JSON cache moved to shared/workflow_support) |
| external_service_clients/keyword_data_apis/cached_http_transport.py | 110 | FIXED (S: JsonCache -> shared/workflow_support/json_file_cache.JsonFileCache; JsonCache.from_env -> keyword_provider_cache_from_env(); earlier pass: S: provider_env_flag / env_number -> provider_env_settings.py, refresh_access_token -> google_oauth_token_refresher.py, utc_now -> shared/workflow_support/utc_timestamp.py; transport + cache only) |
| external_service_clients/keyword_data_apis/dataforseo_client.py | 167 | FIXED (D: verifier=None constructor param (EnvironmentVerifier is stateless, so one instance per client = per-call construction)) |
| external_service_clients/keyword_data_apis/google_ads_keyword_planner_client.py | 140 | FIXED (D: verifier=None constructor param (stateless EnvironmentVerifier)) |
| external_service_clients/keyword_data_apis/google_autocomplete_questions_client.py | 89 | OK |
| external_service_clients/keyword_data_apis/google_oauth_token_refresher.py | 18 | FIXED (NEW: GOOGLE_TOKEN_URL, refresh_access_token (moved as is)) |
| external_service_clients/keyword_data_apis/google_search_console_client.py | 91 | FIXED (D: verifier=None constructor param (stateless EnvironmentVerifier)) |
| external_service_clients/keyword_data_apis/google_trends_client.py | 60 | FIXED (utc_now -> utc_now_iso_with_z_suffix) |
| external_service_clients/keyword_data_apis/provider_env_settings.py | 31 | FIXED (NEW: provider_env_flag, env_number (moved as is)) |
| external_service_clients/openrouter_llm/__init__.py | 30 | OK |
| external_service_clients/openrouter_llm/chat_model_factory.py | 51 | FIXED (D: verifier=None / usage_tracker_factory=None constructor params (EnvironmentVerifier(), UsageTracker built per create() as before)) |
| external_service_clients/openrouter_llm/model_call_retry.py | 106 | FIXED (O: classify_error -> ERROR_CLASSIFICATION_RULES_IN_PRIORITY_ORDER over ProviderErrorFacts (status / text computed lazily at the same step as before)) |
| external_service_clients/openrouter_llm/model_reply_json_parsing.py | 30 | OK |
| external_service_clients/openrouter_llm/model_tier_selection.py | 65 | OK |
| external_service_clients/openrouter_llm/prompt_cache_and_json_schema.py | 43 | OK |
| external_service_clients/openrouter_llm/token_usage_tracking.py | 184 | FIXED (module-level mutable USAGE dict + _LOCK -> TokenUsageLedger class (add_call / summary / reset, own lock) with one PROCESS_USAGE_LEDGER instance; record_usage(..., ledger=None) injectable; trace file has its own TRACE_FILE_LOCK. Function API unchanged) |
| external_service_clients/openrouter_llm/validated_skill_writer.py | 122 | OK |
| external_service_clients/typesafe_jev/__init__.py | 5 | OK |
| external_service_clients/typesafe_jev/jev_decision_model_client.py | 146 | FIXED (D: payload_log=None constructor param (default PayloadLog(evidence_dir))) |
| keyword_research/__init__.py | 35 | OK |
| keyword_research/__main__.py | 47 | OK |
| keyword_research/keyword_candidate_generation/__init__.py | 23 | OK |
| keyword_research/keyword_candidate_generation/business_profile_validation.py | 77 | OK |
| keyword_research/keyword_candidate_generation/business_profiler.py | 25 | OK |
| keyword_research/keyword_candidate_generation/candidate_validation.py | 250 | FIXED (O: candidate_error 17 guards -> CANDIDATE_RULES_IN_PRIORITY_ORDER (CandidateRule matches/message over CandidateUnderReview, derived values computed on first use)) |
| keyword_research/keyword_candidate_generation/keyword_generation_limits.py | 16 | OK |
| keyword_research/keyword_candidate_generation/keyword_skill_writer.py | 101 | OK |
| keyword_research/keyword_candidate_generation/keyword_text_checks.py | 108 | OK |
| keyword_research/keyword_candidate_generation/llm_keyword_generator.py | 156 | FIXED (DIP: `profiler` constructor parameter (default BusinessProfiler(self.writer))) |
| keyword_research/keyword_candidate_generation/metric_field_guard.py | 29 | OK |
| keyword_research/keyword_data_collection/__init__.py | 16 | OK |
| keyword_research/keyword_data_collection/derived_keyword_metrics.py | 252 | FIXED (www step of host_without_www_or_empty via shared host_without_www; earlier pass: O: serp_page_type_guess 6-branch chain -> SERP_PAGE_TYPE_RULES_IN_PRIORITY_ORDER) |
| keyword_research/keyword_data_collection/keyword_data_aggregator.py | 309 | OK (re-checked: every provider client and the enrichment_strategy_factory are constructor parameters; from_env() builds them through KeywordDataProviderFactory; the default GoogleTrendsClient only wraps the injected DataForSEO client) |
| keyword_research/keyword_data_collection/keyword_data_provider_factory.py | 35 | OK |
| keyword_research/keyword_data_collection/keyword_enrichment_strategies.py | 140 | FIXED (utc_now -> utc_now_iso_with_z_suffix) |
| keyword_research/keyword_data_collection/keyword_enrichment_strategy_factory.py | 31 | OK |
| keyword_research/keyword_data_collection/provider_response_readers.py | 45 | FIXED (utc_now -> utc_now_iso_with_z_suffix; earlier pass: naming: renamed from provider_response_helpers.py) |
| keyword_research/keyword_domain_models.py | 265 | FIXED (NEW: enums, dataclasses, to_dict, KEYWORD_RESEARCH_SCHEMA_VERSION (contracts.py split, no re-export)) |
| keyword_research/keyword_evaluation/__init__.py | 14 | OK |
| keyword_research/keyword_evaluation/accept_reject_decision.py | 379 | FIXED (O: rejection_reasons / review_reasons if-chains -> REJECT_ROWS (RejectRow R1-R10) / REVIEW_ROWS (ReviewRow V1-V4) tables, every matching row collected in table order (same codes, messages and order); earlier pass: naming: _n -> _noul_answer; earlier pass: decide 93 -> 37 lines: JevAnswerReading (answers read once: bands, intents, raw scores) + rejection_reasons (R1-R10) + review_reasons (V1-V4); E1/H1/V5/A1 stay in decide; same reason text and order) |
| keyword_research/keyword_evaluation/composite_keyword_score.py | 104 | OK |
| keyword_research/keyword_evaluation/hard_rejection_gates.py | 221 | FIXED (O: run_gates (one block per gate) -> HARD_GATES tuple of 8 gate functions over GateInputs (the last, missing_data_soft_flag, reads the earlier hits); www step via shared host_without_www) |
| keyword_research/keyword_evaluation/jev_keyword_judge.py | 155 | OK |
| keyword_research/keyword_evaluation/jev_question_catalog.py | 268 | OK (re-checked: question catalog constants + small readers; data, no logic to split) |
| keyword_research/keyword_page_assignment/__init__.py | 17 | FIXED (U: docstring: renamed accessor; docstring: renamed accessors) |
| keyword_research/keyword_page_assignment/cannibalization_resolver.py | 92 | FIXED (caller of demote_to_rejected) |
| keyword_research/keyword_page_assignment/content_gap_finder.py | 30 | FIXED (caller of evidence_metric_value) |
| keyword_research/keyword_page_assignment/keyword_record_accessors.py | 102 | FIXED (U: naming: judgment -> first_non_empty_judge_answer; earlier pass: naming: metric -> evidence_metric_value, demote -> demote_to_rejected; earlier pass: naming: renamed from keyword_record_helpers.py) |
| keyword_research/keyword_page_assignment/keyword_to_page_assigner.py | 75 | FIXED (D: cannibalization_resolver=None constructor param (default CannibalizationResolver(judge, thresholds) as before)) |
| keyword_research/keyword_page_assignment/page_keyword_plan_builder.py | 79 | FIXED (U: caller of first_non_empty_judge_answer; naming: status -> plan_completeness_status; caller of evidence_metric_value) |
| keyword_research/keyword_page_assignment/primary_keyword_selector.py | 59 | FIXED (caller of demote_to_rejected) |
| keyword_research/keyword_page_assignment/topic_cluster_builder.py | 51 | FIXED (caller of evidence_metric_value) |
| keyword_research/keyword_report_metadata_types.py | 52 | FIXED (NEW: ReportsGenerationMetadata, ReportsJevMode, ReportsJudgeFilters, ReportsCosts) |
| keyword_research/keyword_report_output/__init__.py | 9 | OK |
| keyword_research/keyword_report_output/keyword_report_writer.py | 302 | FIXED (U: caller of first_non_empty_judge_answer; naming: cell -> csv_cell_text, row -> csv_row_values, reasons -> rejection_reasons_for_csv; earlier pass: O: filter_stage -> FILTER_STAGE_RULES_IN_PRIORITY_ORDER; earlier pass: write() split into write_csv / write_keyword_map / write_page_files + summary, same file order; class keeps one job (write seo_reports/keywords/) |
| keyword_research/keyword_research_component_factory.py | 35 | OK |
| keyword_research/keyword_research_nodes/__init__.py | 30 | FIXED (docstring lists the renamed node modules) |
| keyword_research/keyword_research_nodes/business_profile_node.py | 45 | OK |
| keyword_research/keyword_research_nodes/competitor_discovery_node.py | 70 | OK |
| keyword_research/keyword_research_nodes/enrich_keyword_metrics_node.py | 76 | FIXED (naming: EnrichKeywordMetricsNode (was enrich_node.EnrichNode; name 'enrich'); utc_now_iso_with_offset) |
| keyword_research/keyword_research_nodes/expand_keyword_candidates_node.py | 42 | FIXED (naming: ExpandKeywordCandidatesNode (was expand_node.ExpandNode; name 'expand')) |
| keyword_research/keyword_research_nodes/finish_page_loop_node.py | 22 | FIXED (naming: FinishPageLoopNode (was finish_node.FinishNode; name 'finish')) |
| keyword_research/keyword_research_nodes/generate_keyword_candidates_node.py | 61 | FIXED (naming: GenerateKeywordCandidatesNode (was generate_node.GenerateNode; name 'generate')) |
| keyword_research/keyword_research_nodes/judge_keyword_candidates_node.py | 63 | FIXED (naming: JudgeKeywordCandidatesNode (was judge_node.JudgeNode; name 'judge')) |
| keyword_research/keyword_research_nodes/keyword_research_node_factory.py | 77 | FIXED (registries list the renamed node classes) |
| keyword_research/keyword_research_nodes/keyword_to_page_mapping_node.py | 27 | FIXED (naming: KeywordToPageMappingNode (was map_node.MapNode; name 'map')) |
| keyword_research/keyword_research_nodes/load_page_briefs_node.py | 52 | FIXED (naming: LoadPageBriefsNode (was load_node.LoadNode; name 'load')) |
| keyword_research/keyword_research_nodes/page_candidate_pool.py | 44 | OK |
| keyword_research/keyword_research_nodes/research_loop_node.py | 58 | OK |
| keyword_research/keyword_research_nodes/site_accepted_keywords.py | 35 | OK |
| keyword_research/keyword_research_nodes/write_keyword_reports_node.py | 31 | FIXED (naming: WriteKeywordReportsNode (was write_node.WriteNode; name 'write'); utc_now_iso_with_offset) |
| keyword_research/keyword_research_protocols.py | 75 | FIXED (NEW: ResearchToolkit, KeywordGenerator, KeywordJudge, KeywordGeneratorWithResearchContext) |
| keyword_research/keyword_research_settings.py | 44 | OK |
| keyword_research/keyword_research_state.py | 90 | OK |
| keyword_research/keyword_research_workflow.py | 221 | FIXED (D: inline EnvironmentVerifier() in run -> verifier=None constructor parameter (EnvironmentVerifier is stateless); earlier pass: D: site_accepted_keywords=None / node_factory_class=None constructor params (defaults SiteAcceptedKeywords(), KeywordResearchNodeFactory)) |
| keyword_research/keyword_text_normalization.py | 55 | OK (re-checked: KEYWORD_COMPARISON_STOPWORDS is a constant set, never mutated; the rest are small pure functions) |
| keyword_research/page_brief_selector.py | 122 | FIXED (O: site_page_type_from_path if-chain -> SITE_PAGE_TYPE_RULES_IN_PRIORITY_ORDER (article / listing split into two ordered rules)) |
| main.py | 113 | OK |
| report_publishing/__init__.py | 9 | OK |
| report_publishing/commit_budget_planner.py | 61 | FIXED (O: commit_priority if-chain -> COMMIT_PRIORITY_RULES_IN_PRIORITY_ORDER) |
| report_publishing/github_pull_request_publisher.py | 188 | OK |
| report_publishing/pull_request_body_renderer.py | 68 | OK |
| report_publishing/report_bundle_writer.py | 80 | OK |
| report_publishing/report_path_scrubber.py | 12 | OK |
| seo_optimization/__init__.py | 24 | FIXED (docstring mentions SeoOptimizationNodeFactory) |
| seo_optimization/__main__.py | 48 | OK |
| seo_optimization/change_proposals/__init__.py | 7 | OK |
| seo_optimization/change_proposals/change_operations.py | 295 | ACCEPTED (owner decision: keep Tool wrapper classes) (static-method Tool class; one job: build change / advice records; infer_scope -> EDIT_SCOPE_RULES_IN_PRIORITY_ORDER (third pass)) |
| seo_optimization/change_proposals/expected_page_preview_renderer.py | 174 | FIXED (U: naming: block / section -> render_block_html / render_section_html (module functions and Tool wrapper attributes); earlier pass: O: 6-branch block() tag if-chain -> BLOCK_HTML_RENDERER_BY_TAG, one `_<tag>_html` renderer per tag, paragraph default) |
| seo_optimization/change_proposals/site_wide_change_builder.py | 283 | FIXED (O: served_state status branches -> SERVED_STATE_RULES_IN_PRIORITY_ORDER; naming: qa_check_data -> qa_check_result_data; earlier pass: vague `qa_data` -> qa_check_data. S: site_file_changes 61 -> 26 lines, one named step per file in the old order: robots_txt_file_change, sitemap_xml_file_change, llms_txt_page_lines + home_page_summary, llms_txt_file_change; stack list -> STATIC_OUTPUT_IN_PUBLIC_STACKS) |
| seo_optimization/content_validation/__init__.py | 14 | OK |
| seo_optimization/content_validation/answer_shape_checks.py | 56 | FIXED (NEW: require_json_keys (was require), text_length, word counts, string_list, one_of, heading_hierarchy, SELF_REFERENCE / WEAK_ALT) |
| seo_optimization/content_validation/content_block_checks.py | 120 | FIXED (NEW: block_texts -> BLOCK_TEXTS_READER_BY_TAG, block shape rule chain -> BLOCK_SHAPE_CHECK_BY_TAG (pure key dispatch), check_block) |
| seo_optimization/content_validation/content_policy.py | 89 | OK |
| seo_optimization/content_validation/content_validators.py | 55 | FIXED (S: 39 functions split into 7 modules by concern; the ContentValidators Tool wrapper (owner decision) stays and delegates; attributes follow the renames require_json_keys / require_numbers_grounded / extract_numbers / token_jaccard_similar; earlier pass: O: check_block if/elif -> BLOCK_SHAPE_RULES_IN_PRIORITY_ORDER, 4 BlockShapeRule objects (ul/ol, table, dl, figure); the shared non-empty-text / paragraph-length check is the final default (_check_text_block). The static-method Tool class stays (owner decision: keep Tool wrapper classes); stopword frozen constant) |
| seo_optimization/content_validation/keyword_coverage_checks.py | 51 | FIXED (NEW: contains_query, covers_question, primary_in, support_ratio) |
| seo_optimization/content_validation/keyword_density.py | 105 | FIXED (NEW: phrase_count, density, no_stuffing, keyword_caps, entity_count / entity_cap, keeps_client_terms) |
| seo_optimization/content_validation/link_and_anchor_checks.py | 34 | FIXED (NEW: inline_links, check_anchor, check_inline_links_and_markup, GENERIC_ANCHORS / INLINE_LINK) |
| seo_optimization/content_validation/number_grounding.py | 69 | FIXED (NEW: extract_numbers (was numbers), spelled_numbers, corpus_numbers, ungrounded_numbers, require_numbers_grounded (was grounded)) |
| seo_optimization/content_validation/text_tokenization.py | 65 | FIXED (NEW: markup stripping, word tokens, stopwords, shingles, content_tokens, token_jaccard_similar (was similar), moved from content_validators) |
| seo_optimization/json_ld_structured_data/__init__.py | 11 | OK |
| seo_optimization/json_ld_structured_data/json_ld_node_builders.py | 162 | OK |
| seo_optimization/json_ld_structured_data/json_ld_property_checks.py | 99 | FIXED (naming: Issues -> JsonLdIssueCollector) |
| seo_optimization/json_ld_structured_data/json_ld_type_rules.py | 292 | OK (re-checked: already a rule-class family + JsonLdTypeRuleRegistry (Open/Closed: a new type = one class + one registry entry)) |
| seo_optimization/json_ld_structured_data/json_ld_validation_rules.py | 128 | OK |
| seo_optimization/json_ld_structured_data/json_ld_vocabulary.py | 68 | OK |
| seo_optimization/json_ld_structured_data/visible_page_facts/__init__.py | 17 | OK |
| seo_optimization/json_ld_structured_data/visible_page_facts/breadcrumb_and_child_page_facts.py | 46 | OK |
| seo_optimization/json_ld_structured_data/visible_page_facts/how_to_and_faq_facts.py | 68 | OK |
| seo_optimization/json_ld_structured_data/visible_page_facts/identity_and_contact_facts.py | 61 | OK |
| seo_optimization/json_ld_structured_data/visible_page_facts/image_and_video_facts.py | 84 | OK |
| seo_optimization/json_ld_structured_data/visible_page_facts/offer_and_rating_facts.py | 122 | OK |
| seo_optimization/json_ld_structured_data/visible_page_facts/page_text_facts.py | 77 | OK |
| seo_optimization/json_ld_structured_data/visible_page_facts/publication_date_facts.py | 53 | OK |
| seo_optimization/json_ld_structured_data/visible_page_facts/showcase_facts.py | 39 | OK |
| seo_optimization/json_ld_structured_data/visible_page_facts/software_application_facts.py | 56 | OK |
| seo_optimization/llm_content_writer/__init__.py | 5 | OK |
| seo_optimization/llm_content_writer/content_writer.py | 138 | FIXED (naming: structured -> model_with_json_schema_output) |
| seo_optimization/new_article_generation/__init__.py | 21 | FIXED (docstring lists article_placeholder_illustration_renderer.py; earlier pass: docstring lists the new article_validator.py) |
| seo_optimization/new_article_generation/article_fact_checker.py | 77 | OK |
| seo_optimization/new_article_generation/article_generation_pipeline.py | 189 | FIXED (vague method `one` -> write_one_article. run() 57 lines left linear (gather inputs -> plan -> one article per brief -> site changes)) |
| seo_optimization/new_article_generation/article_placeholder_illustration_renderer.py | 50 | FIXED (NEW: PALETTES, wrap_words_to_lines (was wrap), placeholder_illustration_svg (was illustration), moved from article_publisher) |
| seo_optimization/new_article_generation/article_planner.py | 131 | FIXED (import of is_source_recent) |
| seo_optimization/new_article_generation/article_publisher.py | 86 | FIXED (S: SVG placeholder drawing (PALETTES, wrap, illustration) moved to article_placeholder_illustration_renderer.py) |
| seo_optimization/new_article_generation/article_renderer.py | 206 | FIXED (import of is_source_recent; earlier pass: O: 9-branch block_md tag if-chain -> BLOCK_MARKDOWN_RENDERER_BY_TAG, one `_<tag>_md` renderer per tag (same keys as BLOCK_VALIDATOR_BY_TAG)) |
| seo_optimization/new_article_generation/article_rules.py | 265 | ACCEPTED (owner decision: keep Tool wrapper classes) (static-method Tool class ArticleRules; naming: fresh -> is_source_recent) |
| seo_optimization/new_article_generation/article_validator.py | 352 | FIXED (naming: unit -> validate_text_unit, block -> validate_block; earlier pass: NEW (SRP): ArticleValidator, ARTICLE_SCHEMA, word_target moved out of article_writer.py; block() tag if/elif chain (7 branches) -> BLOCK_VALIDATOR_BY_TAG registry, one method per block tag (paragraph/subheading/list/table/figure/image_brief/diagram). Class is 285 lines / 18 short methods but has one job (validate one article)) |
| seo_optimization/new_article_generation/article_writer.py | 54 | FIXED (now only ArticleWriter (file name == class); validator_class injectable (default ArticleValidator). D: the writer rebuilt with 4 attempts (C-D12) is now a named step writer_with_four_attempts() using the injectable content_writer_class (default ContentWriter, still imported on first use: import cycle)) |
| seo_optimization/new_article_generation/competitor_fetcher.py | 122 | FIXED (cache = shared JsonFileCache) |
| seo_optimization/new_article_generation/competitor_pattern_analyzer.py | 147 | FIXED (naming: share -> truthy_fraction, med -> rounded_median; earlier pass: naming: renamed from competitor_analyzer.py to match CompetitorPatternAnalyzer) |
| seo_optimization/new_article_generation/competitor_research.py | 134 | FIXED (naming: page -> fetch_extracted_page; domain -> shared url_netloc_without_www) |
| seo_optimization/new_article_generation/duckduckgo_web_search.py | 57 | FIXED (result domain via shared url_netloc_without_www (same text as the inline copy); earlier pass: DIP: `fetcher` constructor parameter (default CompetitorFetcher(get, cache))) |
| seo_optimization/new_article_generation/html_content_extractor.py | 314 | FIXED (naming: renamed from html_extractor.py to match HtmlContentExtractor; _Parser -> _ArticleHtmlParser) |
| seo_optimization/new_article_generation/serp_source.py | 83 | FIXED (naming: fallback -> web_search_fallback_results, top -> top_search_results; host via shared host_without_www) |
| seo_optimization/on_page_seo_checks/__init__.py | 14 | OK |
| seo_optimization/on_page_seo_checks/content_quality_check.py | 198 | FIXED (naming: texts -> page_copy_texts_or_paragraphs; earlier pass: check_content_quality 81 -> 18 lines: note_thin_or_duplicate_content, note_long_paragraphs_and_readability, note_placeholder_and_boilerplate, note_depth_and_formats_vs_competitors) |
| seo_optimization/on_page_seo_checks/eeat_advice_check.py | 91 | OK |
| seo_optimization/on_page_seo_checks/head_hygiene_check.py | 260 | FIXED (O: px_width if/elif -> CHARACTER_WIDTH_RULES_IN_PRIORITY_ORDER, 4 CharacterWidthRule objects (narrow table, wide table, upper case, digit); no rule = AVERAGE_LOWERCASE_WIDTH 540) |
| seo_optimization/on_page_seo_checks/heading_structure_check.py | 183 | FIXED (check_heading_structure 88 -> 20 lines: demote_extra_h1s, note_h1_placement_and_visibility, note_empty_headings, note_outline_order, note_duplicate_and_long_headings, note_long_page_without_h2) |
| seo_optimization/on_page_seo_checks/image_alt_and_internal_links_check.py | 210 | FIXED (O: image_alt_quality_status if-chain -> ALT_QUALITY_RULES_IN_PRIORITY_ORDER; earlier pass: check_media_links 109 -> 26 lines: images_needing_alt, links_with_generic_anchors, media_links_answer_validator (the model-answer validator), alt_text_changes, anchor_text_changes, new_internal_link_changes) |
| seo_optimization/on_page_seo_checks/keyword_placement_check.py | 120 | OK |
| seo_optimization/on_page_seo_checks/link_accessibility_check.py | 73 | FIXED (link host via shared url_hostname_without_www) |
| seo_optimization/on_page_seo_checks/page_plan_check.py | 492 | FIXED (U: caller of render_section_html; plan_changes 78 -> 8 lines in page order: title_and_description_changes, h1_change, outline_heading_changes, main_content_changes. S: check_page_plan 65 -> 14 lines: page_plan_inputs (PagePlanInputs dataclass instead of 17 closure variables), page_plan_packet, validate_page_plan_answer, unanswerable_question_inputs) |
| seo_optimization/on_page_seo_checks/search_intent_check.py | 155 | FIXED (S: check_intent 62 -> 13 lines: search_intent_packet, keyword_fields_the_model_answers, and the validator closure -> validate_search_intent_answer = validate_model_keyword_fields, validate_page_identity_fields, validated_model_cluster, apply_researched_plan (same order)) |
| seo_optimization/on_page_seo_checks/social_meta_check.py | 111 | OK |
| seo_optimization/optimization_report_output/__init__.py | 6 | OK |
| seo_optimization/optimization_report_output/onpage_report_writer.py | 230 | FIXED (naming: trimmed -> check_result_without_change_lists, counts -> count_by_field; earlier pass: vague `model_info` -> model_tiers_and_usage (JSON key `model` unchanged)) |
| seo_optimization/optimization_report_output/onpage_reports_git_publisher.py | 36 | FIXED (naming: git -> run_git_command) |
| seo_optimization/quality_assurance_checks/__init__.py | 6 | OK |
| seo_optimization/quality_assurance_checks/fact_check_freshness_check.py | 235 | FIXED (S: check_fact_check 63 -> 22 lines: verify_model_written_changes (+ checks_written_by_model), future_years, freshness_advice, publication_date_changes, then helpfulness / verdict as before) |
| seo_optimization/quality_assurance_checks/qa_consolidation_check.py | 261 | FIXED (O: checklist items dict + after_fields dict + four `if key ==` overrides -> CHECKLIST_ITEMS tuple of ChecklistItem(name, is_met_before, after_fields, after_outcome) over ChecklistPageFacts (same item order, same evaluation order and output); naming: outcome -> change_state_for_fields) |
| seo_optimization/seo_check_framework/__init__.py | 11 | FIXED (docstring: bare_host moved) |
| seo_optimization/seo_check_framework/base_seo_check.py | 38 | OK |
| seo_optimization/seo_check_framework/check_change_targets.py | 39 | FIXED (NEW: first_main_edit, add_target, platform_change) |
| seo_optimization/seo_check_framework/check_result_shape.py | 26 | FIXED (NEW: check_result (was check_result_helpers.result) + strings_in) |
| seo_optimization/seo_check_framework/page_context_readers.py | 32 | FIXED (bare_host moved to shared/workflow_support/url_host_names.host_without_www; earlier pass: NEW: bare_host, page_headers, owns_site_items, site_url_set, numbers_allowed) |
| seo_optimization/seo_check_framework/page_type_classification.py | 42 | FIXED (NEW: page_type() with PAGE_TYPE_RULES_IN_PRIORITY_ORDER (was the if-chain in check_result_helpers)) |
| seo_optimization/seo_check_framework/prior_check_result_readers.py | 56 | FIXED (NEW: RESEARCHED / HYPOTHESIS, intent_check_data, researched_plan, keywords_of, names_of, plan_of, brand, site_type) |
| seo_optimization/seo_check_framework/seo_check_factory.py | 127 | OK |
| seo_optimization/seo_optimization_workflow.py | 352 | FIXED (O/D: six node classes built inline in build_graph -> SeoOptimizationNodeFactory (NODES_IN_GRAPH_ORDER, one SeoCheckNode per check), injected as node_factory_class; nodes still created when the graph is built; same graph; earlier pass: DIP: LoadReportsNode(reports_loader, page_context_builder, max_pages), SiteWideChangesNode(site_change_builder), WriteOnpageReportsNode(report_writer) take collaborators instead of constructing them in __call__; SeoCheckNode / CompetitorResearchNode read SEO_ONPAGE_CONCURRENCY in the constructor (nodes are built in build_graph() at run(), same timing); SeoOptimizationWorkflow gains keyword-only reports_loader / page_context_builder / site_change_builder / report_writer; inner `one` -> research_one_page. Graph stays a straight line) |
| seo_optimization/technical_seo_checks/__init__.py | 16 | FIXED (docstring lists robots_txt_parsing.py) |
| seo_optimization/technical_seo_checks/crawlability_check.py | 353 | FIXED (O: _state -> robots_or_sitemap_file_presence_state + FILE_PRESENCE_STATE_RULES_IN_PRIORITY_ORDER (kept apart from site_wide_change_builder.served_state on purpose: any explicit string, no status_kind, no redirect/error/present from the status; documented); naming: _dict / _list / _gaps -> dict_or_empty / list_or_empty / exploration_gap_codes; robots.txt diagnostics parser moved to robots_txt_parsing.py; earlier pass: S: robots_txt_policy_findings 53 -> 26 lines: ai_crawler_policies, robots_txt_site_wide_advice; the other functions were already small, one finding group each) |
| seo_optimization/technical_seo_checks/hreflang_i18n_check.py | 241 | FIXED (S: hreflang_findings 63 -> 17 lines: is_english_site, invalid_code_findings, duplicate_and_relative_href_findings, self_and_x_default_findings, canonical_alignment_findings, return_tag_findings (advice order unchanged)) |
| seo_optimization/technical_seo_checks/indexability_check.py | 417 | FIXED (S: robots_rules / _rule_regex / robots_allows moved to robots_txt_parsing.py; config locations from hosting_config_locations; host comparison via shared host_without_www; earlier pass: S: robots_meta_and_header_findings 58 -> 15 lines: robots_directive_advice, unavailable_after_advice, robots_conflict_advice, googlebot_meta_findings, x_robots_tag_noindex_findings; canonical_findings 62 -> 15 lines: duplicate_canonical_findings, canonical_form_findings, canonical_target_findings, other_canonical_signal_findings) |
| seo_optimization/technical_seo_checks/link_hygiene_check.py | 309 | FIXED (host comparison via shared host_without_www (was page_context_readers.bare_host); earlier pass: check_link_hygiene 137 -> 15 lines: LinkFixCollector (one fix per link/field) + scan_page_links, note_link_list_findings, note_missing_main_content_internal_links, note_duplicate_anchors, note_orphan_and_click_depth, called in the original order) |
| seo_optimization/technical_seo_checks/media_technical_check.py | 192 | FIXED (check_media_technical 79 -> 12 lines: per_image_changes, lcp_fetchpriority_finding, alt_and_filename_advice (+ weight advice inline)) |
| seo_optimization/technical_seo_checks/page_technical_basics_check.py | 345 | FIXED (config locations from hosting_config_locations; earlier pass: check_technical 91 -> 20 lines: robots_meta_change, html_lang_change, viewport_change, client_side_shell_findings, soft_404_site_change, trailing_slash_advice, mobile_parity_and_slug_advice) |
| seo_optimization/technical_seo_checks/performance_check.py | 235 | FIXED (config location from hosting_config_locations) |
| seo_optimization/technical_seo_checks/robots_txt_parsing.py | 116 | FIXED (NEW: parse_robots_txt_with_diagnostics (was crawlability_check.parse_robots_with_diagnostics) + allow_disallow_rules_for_user_agent / robots_pattern_regex / robots_txt_allows_path (were indexability_check.robots_rules / _rule_regex / robots_allows): robots.txt read in one module, the two parsers kept apart (they group User-agent lines differently)) |
| seo_optimization/technical_seo_checks/security_check.py | 179 | FIXED (config locations from hosting_config_locations; host comparison via shared host_without_www) |
| seo_optimization/technical_seo_checks/structured_data_check.py | 500 | FIXED (S: assemble_json_ld_graph 68 lines -> + page_node_type_for() + site_level_nodes(); earlier pass: O: schema_page_kind -> SCHEMA_PAGE_KIND_RULES_IN_PRIORITY_ORDER; S: check_structured_data 79 lines -> assemble_json_ld_graph() (JsonLdGraphAssembly) + validation_summary(); earlier pass: check_structured_data 134 -> 79 lines: main_entity_nodes, visible_content_nodes, existing_markup_on_page, json_ld_changes (same node / client-input order). Remaining body = fact gathering + graph assembly; `check_` prefix flagged as VAGUE is a false positive (contains "data" of structured_data) |
| seo_pipeline/__init__.py | 8 | OK |
| seo_pipeline/seo_pipeline_orchestrator.py | 173 | OK (re-checked: flat on purpose (owner): one method per step, explicit add_node / add_edge lines in build_graph (19 lines), SeoStageWorkflowFactory injected; no helper can be extracted without touching the step methods or edges) |
| seo_pipeline/seo_pipeline_state.py | 28 | OK |
| seo_pipeline/seo_stage_workflow_factory.py | 48 | OK (re-checked: it is the Factory - one create_* method per pipeline step; constructing each stage is its job) |
| shared/__init__.py | 8 | OK |
| shared/config/__init__.py | 12 | OK |
| shared/config/agent_model_settings.py | 35 | FIXED (NEW: AgentModelSettings (moved as is; file name = class name)) |
| shared/config/agent_tool_registry.py | 206 | FIXED (naming: _CE / _KR -> CODEBASE_EXPLORATION_PACKAGE / KEYWORD_RESEARCH_PACKAGE; module strings follow the file renames) |
| shared/config/environment_settings.py | 34 | OK |
| shared/config/framework_head_tag_recipes.py | 255 | OK |
| shared/config/llm_model_settings.py | 109 | FIXED (file != class: AgentModelSettings moved to agent_model_settings.py; this module is the settings table (tiers, prices, AGENT_MODELS)) |
| shared/config/prompts/__init__.py | 17 | OK |
| shared/config/prompts/prompt_file_parser.py | 16 | OK |
| shared/config/prompts/system_prompts.py | 77 | OK |
| shared/config/signal_profiles/__init__.py | 11 | OK |
| shared/errors/__init__.py | 35 | OK |
| shared/errors/error_reporting.py | 87 | OK |
| shared/errors/exceptions.py | 25 | OK |
| shared/errors/exit_codes.py | 5 | OK |
| shared/precondition_verifiers/__init__.py | 22 | OK |
| shared/precondition_verifiers/environment_verifier.py | 75 | OK |
| shared/precondition_verifiers/github_verifier.py | 55 | OK |
| shared/precondition_verifiers/input_verifier.py | 62 | OK |
| shared/workflow_support/__init__.py | 13 | FIXED (docstring lists json_file_cache.py, url_host_names.py and both UTC functions) |
| shared/workflow_support/json_file_cache.py | 60 | FIXED (NEW: JsonFileCache (was cached_http_transport.JsonCache, moved as is without the keyword-provider from_env) - shared by HttpTransport and CompetitorFetcher) |
| shared/workflow_support/langgraph_state_reducers.py | 23 | OK |
| shared/workflow_support/ordered_rule_chain.py | 26 | OK (NEW: first_matching_rule(), the Chain of Responsibility helper behind every `*_RULES_IN_PRIORITY_ORDER` tuple) |
| shared/workflow_support/step_logger.py | 53 | OK |
| shared/workflow_support/url_host_names.py | 30 | FIXED (NEW: host_without_www (was page_context_readers.bare_host), url_netloc_without_www (was competitor_research.domain and duckduckgo / serp_source inline copies), url_hostname_without_www (link_accessibility / page_link_records copies); differing readers keep their own precise names) |
| shared/workflow_support/utc_timestamp.py | 21 | FIXED (utc_now -> utc_now_iso_with_z_suffix; + utc_now_iso_with_offset (was keyword_research_nodes/utc_timestamp.utc_timestamp_iso; that module deleted); each keeps its exact format; earlier pass: NEW: utc_now (moved from cached_http_transport; its datetime import moved to module level)) |
