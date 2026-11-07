# Repository audit

> Historical document: written before the pipeline-aligned layout of [ADR 0004](../decisions/0004-pipeline-aligned-layout.md). Old paths map to new ones in [learning-layout-rename-map.md](learning-layout-rename-map.md).

Date: 2026-11-06. Branch: `refactor/oop-structure` (on top of the uncommitted feature-first layout move, ADR 0001).
Spec: [architecture-spec.md](architecture-spec.md). Plan: [refactoring-plan.md](refactoring-plan.md).

## Method

- Every `.py` file under `src/seo_agents/` was read (224 files, ~37.7k lines), split into four non-overlapping slices
  audited in parallel: **A** `repo_analysis/agents/**` + `repo_analysis/tools/**` (71 files), **B** rest of
  `repo_analysis/` (20 files), **C** `onpage/**` + `site_reports/**` (65 files), **K** `keyword_research/**`,
  `infrastructure/**`, `config/**`, `runtime/**`, `sandbox/**`, `main.py`, `orchestrator.py`, `__init__.py`
  (68 files), plus `scripts/` and `pyproject.toml`.
- Dead code was verified with grep across `src/`, `tests/`, `scripts/`, `docs/`. Duplicates were verified by grep or
  AST comparison. Both bugs were reproduced by running the code.
- Each section ends with a "Modules reviewed" list naming every file of that slice with its verdict, so no module is
  skipped silently.
- Baseline: 781 tests pass; a behaviour snapshot of `repo_analysis` + `onpage` over the 19 fixture sites
  (1,056 output files) is deterministic run-to-run.

## Overall assessment

The feature-first layout is sound and the import-direction rules hold. The remaining friction is local:

1. **Dead code** that only references itself (an unused adapter registry, ~25 constants/functions/classes).
2. **Copied helpers**: JSON-pointer escaping (9 copies), Google OAuth refresh (2), shared change builders living in
   individual checks (causing an import cycle with lazy shims), `human_date`, `shingles`, `bare_host`, `CHROME`,
   front-matter regex, result classes, provider error capture (7 copies).
3. **Oversized functions mixing several jobs**: `build_issues` (188 lines), `Attributor.attribute` (198),
   `check_structured_data` (211), `check_page_plan` (155), `ArticleValidator.__call__` (135), `snapshot_repository`
   (149), `analyze_page_inventory` (125), `build_element_index` (109), `create_pr` (81, logic + git I/O),
   `AssembleStage.__call__`, `build_site`, `write_outputs`, `build_and_serve`.
4. **I/O mixed with pure logic / wrong layer**: served-site HTTP probing inside `site_model_builder.py`; the main
   pipeline importing the deprecated legacy package (and `langchain_core`) just for URL helpers; agents importing
   other agents' parsers.
5. **Swallowed errors hiding real bugs**: two `except Exception: pass` blocks that hide a `TypeError` on every call
   (B1, B2).

Look-alike helpers that behave differently (robots parsers, URL normalisers, `env_flag`s, keyword stemmers,
route systems) were **not** merged: merging changes output. They are recorded as DEFER/REJECT with reasons.

## Architect decisions on the auditors' recommendations

| Item | Decision |
| --- | --- |
| A1-A13, B1/B2 (dead-branch deletion only), B4-B13, C1-C16, K1-K13 | **Approved** (see plan) |
| A2 | Approved: `FrameworkRouteAdapters.adapter()` has no caller in src/tests/scripts and is not documented API; listed in the migration summary |
| C-D14 | Approved as a **doc-only** fix: list `onpage/output/pr_publisher.py` (git) and `competitor_fetcher.py` (HTTP) in dependency-rules.md |
| B3 (gap-suggested instances never added), real fix of B1/B2 | **Not approved** here: fixing changes output; documented as known bugs for a product decision |
| Everything marked DEFER/REJECT below | Not approved, reasons in place |

## Known bugs found

Fixed on 2026-11-06 after the user approved output changes (see the follow-up section in
[acceptance-checklist.md](acceptance-checklist.md)). Original findings:

| ID | Where | Effect |
| --- | --- | --- |
| B1 | `site_model_builder.head_scope_for` | Calls `head_scope(fingerprint)` with 3 args, always `TypeError`, falls back to local rule (only path that ever ran) |
| B2 | `exploration_writer.Builder.recipe` | Calls `head_recipe(fingerprint)` with 3 args, always `TypeError`, falls back to `RECIPES` string |
| B3 | `site_model_workflow.expand_suggested_instances` | Passes `'urls'` where the merge reads `'url'` and misreads its tuple result; gap-suggested pages are never added |

---

### Audit A: `repo_analysis/agents/**` and `repo_analysis/tools/**`

Scope: 71 `.py` files, about 12k lines. Every file was read or outlined, and the big ones were read section by section.
Dead code was confirmed with `grep -rn <name> src tests docs scripts`. Constraint for every item: same outputs, same
public names that have callers, same prompts and JSON. Paths below are relative to `src/seo_agents/repo_analysis/`.

Overall: the deterministic agents (`agents/{codebase,crawling_indexing,entity_signals,rendering_performance,security}`)
are already small and readable. Most of the friction is in:
(a) dead code that is only referenced inside its own file (the grep check misses it),
(b) the same small helpers (JSON-pointer escape/resolve, front-matter regex) copied in several places,
(c) a few oversized pure functions that can be split mechanically, and
(d) layering leaks: agents import other agents' parsers, and the site model reaches the legacy package through `tools/http`.
The deprecated `legacy_llm_extractors/` subtree has the largest functions. Most of it should be left alone (DEFER).

---

### APPROVED (safe, behavior-preserving, covered by the existing tests)

#### A1: Remove dead top-level code (no callers in src/, tests/, scripts/)
- `tools/signal_profiles/signal_profile_runner.py:166` `_paths_for = signal_paths  # backwards-compatible private name`. No references.
- `agents/entity_signals/structured_data_agent.py:232` `schema_types_of()`. No references. The brand, local and ai agents read `schema_types` from the result instead.
- `agents/legacy_llm_extractors/legacy_extraction_workflow.py:334` `build_legacy_extraction_graph()`. No references.
- `agents/legacy_llm_extractors/category_extractor_agent.py:292` `extract_category()`. No references. `docs/seo-agents-analysis.html:247` already lists it as dead.
- `tools/parsing/element_index.py:914` `_descendant_literal()`. No references. Its sibling `_descendant_segments` (889) is the one in use.
- `tools/repository/repository_constants.py:26` `GENERIC_ANCHORS`. No importer. `onpage` uses its own copy in `onpage/validation/content_validators.py:13`. Also fix the module docstring (line 1): it says "Small shared helpers for the on-page checks", but the module holds snapshot skip-dirs and legacy report names.
- **Change:** delete them. **Why:** less code to read, and the wrong docstring misleads readers about ownership. **Risk:** low (grep-verified; the tests do not import them). **APPROVE**

#### A2: Remove the unused framework "Adapter" registry in `tools/routing/framework_route_adapters.py`
- Lines about 1351-1460: `LAYOUT_PATTERNS`, `METADATA_DECLARATIONS`, `layout_files()`, `metadata_declarations()`, `build_plan()`, `class Adapter`, `REGISTRY`, `get_adapter()`, and `FrameworkRouteAdapters.adapter()` (1470).
- These are only used inside the file, through `Adapter`. The only way to reach `Adapter` is `FrameworkRouteAdapters.adapter()`, and nothing in src/, tests/ or scripts calls it. `grep -rn "\.adapter(\|build_plan\|layout_files\|metadata_declarations\|get_adapter\|REGISTRY"` returns nothing outside the file. `build_plan` does not run anywhere (the docstring's "runtime/build_serve executes it" is out of date). The used surface is `FrameworkRouteAdapters.routes`, `adapter_routes`, `static_params` and `content_instances` (via `site_model/url_manifest.py`), and that stays.
- **Change:** delete the block and the `adapter()` method. Keep `FrameworkRouteAdapters.routes` (the class is in `config/tool_mapping.TOOL_CLASSES`).
- **Why:** about 120 lines of a 1471-line file that look like live API ("doc §15") but are not. **Risk:** low. It removes a public-looking method, so get a one-line OK from the owner. **APPROVE**

#### A3: One JSON-pointer escape helper instead of 9 inline copies
- Two named copies: `tools/repository/source_index.py:41` `pointer_escape(token)` and `tools/parsing/element_index.py:1513` `escape_pointer(token)` (the latter wraps the token in `str()`).
- Inline `.replace('~', '~0').replace('/', '~1')` at `element_index.py:1072, 1106, 1149, 1165`; `parsing/source_context.py:126, 213`; `agents/legacy_llm_extractors/repository_retrieval_tools.py:268`. One more is outside this slice: `evidence/evidence_bundle.py:75`.
- **Change:** keep one `pointer_escape(token)` in `source_index.py` that applies `str()` (callers pass str/int, so `str()` changes nothing). Import it everywhere else and drop `escape_pointer`, or alias it for one release.
- **Why:** RFC 6901 escaping must be identical everywhere, because pointers are compared across reports. **Risk:** low (pure string function). **APPROVE**

#### A4: One JSON-pointer resolver in the legacy validators
- `agents/legacy_llm_extractors/observation_verification.py:96` `resolve_pointer(document, pointer)` already exists. The same loop is pasted inline in the same file at `validate_observations.relationships`, lines 226-235, and in `repository_retrieval_tools.py:293-300` (`read_prior_report`).
- **Change:** call `resolve_pointer(json_documents[file], pointer)` at line 226. In `read_prior_report`, call `resolve_pointer(value, pointer)`. The except tuple `(KeyError, IndexError, ValueError, TypeError)` already catches the `ValueError('JSON pointer traverses a scalar')` the helper raises, and the user-facing error string does not change.
- **Why:** three copies of security-relevant index parsing (`isascii/isdigit/str(int())`). **Risk:** low (tests: `test_exploration_agents`, `test_agent_handoff`). **APPROVE**

#### A5: Shared front-matter regex
- `tools/content/page_inventory.py:34` and `agents/crawling_indexing/canonicals_redirects_agent.py:220` define the same `FRONT_MATTER` pattern, byte for byte.
- **Change:** have `canonicals_redirects_agent` import `FRONT_MATTER` from `page_inventory` (or from the new tools module in A9). Do not merge `element_index.py:975`: it uses a back-reference (`\1`) and matches differently.
- **Risk:** low. **APPROVE**

#### A6: Public tree-sitter parser accessor; drop the private-import indirection
- `tools/parsing/element_index.py:581` `_parser(language)` is private but imported by `tools/routing/framework_route_adapters.py:771` (`_ts_parser()` exists only to import it lazily) and by `site_model/source_lens.py:29`.
- **Change:** rename it to `tree_sitter_parser(language)` and keep `_parser = tree_sitter_parser` for one cycle. In `spa_routes` (line 780), import it directly in the function and delete `_ts_parser`.
- **Why:** callers should not have to reach into a private name or an extra layer to get a parser. **Risk:** low. Do not touch `parsing/source_context.py:143` (its own per-call parser cache) here; see A-D16. **APPROVE**

#### A7: Move `fetch_baseline` out of the legacy-coupled module
- `tools/http/runtime_observation.py:16` `fetch_baseline()` is used by the non-legacy site model (`site_model/site_model_builder.py:607, 731`, `measurement/page_renderer.py:24`). Its module, however, imports `repo_analysis.evidence.evidence_bundle` at load time, and that module imports `agents.legacy_llm_extractors.repository_retrieval_tools`, which pulls in `langchain_core.tools` and `config.tool_mapping`. So the site model loads the deprecated legacy package just to start a subprocess.
- **Change:** move `fetch_baseline` (subprocess + JSON parse, 14 lines) next to its worker, as a function at the bottom of `tools/http/http_probe.py` or in a new `tools/http/http_baseline.py`. Then `from ... import fetch_baseline` in `runtime_observation.py`, so `runtime_observation.fetch_baseline` still works, and point the 3 callers at the new home.
- **Why:** it separates I/O plumbing (subprocess) from legacy evidence bookkeeping and removes an upward tools → evidence → agents/legacy import for the main pipeline. **Risk:** low (no test patches `runtime_observation.fetch_baseline`, per grep). **APPROVE**

#### A8: Move pure parsers out of agent modules (an agent should not import another agent)
- `agents/codebase/code_exploration_agent.py:13` imports `redirect_rules` from `agents/crawling_indexing/canonicals_redirects_agent.py:244`.
- `agents/entity_signals/ai_search_readiness_agent.py:9` imports `parse_robots` and `robots_policy_for` from `agents/crawling_indexing/sitemap_robots_agent.py:13, 36`.
- These are pure text parsers (hosting rules: `_redirects_file`, `_netlify_toml`, `_json_hosting`, `_server_config`, `_js_config`, `_front_matter_aliases`, `redirect_rules`; plus `parse_robots`, `robots_policy_for`, `parse_sitemap`), and they sit next to agent orchestration code.
- **Change:** a pure move to `tools/repository/hosting_rules.py` (redirect/rewrite and header parsers; `code_exploration_agent._headers_*` can live there too) and `tools/content/robots_sitemap.py`. The agents import from tools. Re-export the moved names from the old modules if anything outside this slice imports them (grep shows only the two agents above).
- **Why:** it gives the dependency direction agents → tools that README/dependency-rules describe and makes the parsers easy to unit-test on their own. **Risk:** low (move only; `tests/test_profiles_regressions.py` imports only `analyze_*` / `check_*`). Do it after A5. **APPROVE**

#### A9: Split `analyze_page_inventory` (125 lines) and remove a quadratic count
- `tools/content/page_inventory.py:127`. One loop body pulls title/meta/link/html tags, headings, heading components, markdown blocks, markup text nodes, anchors, markdown links, media and markdown images.
- **Change:** extract per-file helpers in the current order: `_head_tags(index, path, text, out)`, `_headings(...)`, `_markdown_blocks(...)`, `_markup_text(...)`, `_links(...)`, `_media(...)`. The top function keeps the loop and the final dict. Also, line 185 `sum(1 for b in text_blocks if b['location']['file'] == path)` re-scans every block for every markdown line. Replace it with a local per-file counter, as the markup branch already does (`count`, line 190).
- **Why:** the function mixes several record types in one loop, so a reader has to keep 10 lists in mind at once. **Risk:** low, provided the call order of `index.evidence(...)` stays the same, because evidence ids get `#n` suffixes in call order (`source_index.py:189-194`). Covered by `test_skill_profiles`, `test_repo_context` and `test_profiles_regressions`. **APPROVE**

#### A10: Split `discover_routes` (91 lines) into its three documented phases
- `tools/routing/route_discovery.py:284`. Phases: (1) file conventions, lines about 299-325; (2) code declarations with the parser dispatch, about 326-358; (3) next.config basePath/locale rewrite, about 359-371.
- **Change:** `_convention_routes(index, profile)`, `_declared_routes(index, profile)` and `_apply_next_config(routes, config)`. `discover_routes` calls them and sorts. The module docstring already describes exactly these two sources plus the next.config step.
- **Risk:** low (pure; `tests/test_skill_profiles.py` calls `discover_routes`). Keep evidence call order as in A9. **APPROVE**

#### A11: Extract component linking from `build_element_index` (109 lines)
- `tools/parsing/element_index.py:1728`. Lines 1791-1814 (the import-name → file map, same-file components, Blade `x-` components, Vue PascalCase lookup) are one self-contained step.
- **Change:** `_link_components(elements, refs, files, by_name)`, plus `_resolve_refs(refs, files, aliases, by_name)` for lines 1782-1789. Leave the per-file indexing loop where it is: it mutates 6 collections, and extracting it would only add parameters.
- **Risk:** low (pure; `test_element_index_ir`, `test_site_model`). **APPROVE**

#### A12: Per-task validators in `gap_answer_validation.validate`
- `agents/gap_workers/gap_answer_validation.py:60` (78 lines) is a 6-branch `if kind == ...` chain followed by a shared reason/value_source tail.
- **Change:** `_validate_attribute_value`, `_validate_explain_computed`, `_validate_topic_intent`, `_validate_eeat`, `_validate_enumerate`, `_validate_route_adapter`, and a dict `VALIDATORS = {task: fn}`. `validate()` does the type check, `answer.pop('edit_kind')`, dispatches, then runs the common tail. Error messages stay byte-identical, because they are fed back to the model as retry feedback (`gap_task_solver.py:154`).
- **Risk:** low (`tests/test_gap_workers_v2.py` covers several branches). **APPROVE**

#### A13: Pull pure decisions out of `snapshot_repository` (149 lines, filesystem I/O mixed with policy)
- `tools/repository/repository_snapshot.py:107`. The nested `capture()` (122) and the directory-prune expression (205-209) mix exclusion policy with I/O and nonlocal counters, and the coverage/limitations summary (224-248) is pure.
- **Change, narrow:** (1) `_excluded_dir_reason(path, name, relative_dir, at_root, hugo_site)` returns the reason string or None (the exact current conditional chain). (2) `_summarise(inventory, files, walk_errors, totals, limits)` returns `(limitations, coverage, doc_files)`. Leave `capture()` alone; its nonlocal budget counters are clearest where they are.
- **Why:** the security-relevant exclusion rules become readable and testable without a temp directory. **Risk:** low to medium, because this module is security-sensitive (secrets, symlinks). The extraction is mechanical, and `test_runtime_hardening` / `test_corpus_evidence` exercise it. **APPROVE**

---

### DEFER / REJECT

- **A-D1** `agents/legacy_llm_extractors/repository_retrieval_tools.py:102` `repository_tools` (424 lines of closures). The `@tool` docstrings and `Annotated` descriptions are the model's tool prompts, and the closures share metrics/state. Splitting it risks changing the prompt contract in deprecated, opt-in code. **DEFER** (except A3/A4).
- **A-D2** `category_extractor_agent.py:84` `run_exploration_agent` (206 lines: config + LLM loop + metrics + repair). Deprecated path; heavily patched in tests (`create_agent`, `get_chat_model`). **DEFER**.
- **A-D3** `observation_verification.py:183` `validate_observations` (195 lines). Every error string is model-facing feedback, and splitting it by category would touch many messages. **DEFER** (apply A4 only).
- **A-D4** `element_index.py:596` `parse_script` (291 lines) with nested `visit` (756, 122 lines), `value_of` and `loop_of` closures sharing `data`, `consts` and the sink. Splitting would mean threading 6 to 8 variables through, which is high risk for little gain. **DEFER**.
- **A-D5** `framework_route_adapters.py:780` `spa_routes` (140 lines, tree-sitter walk with nesting). It is complex because the problem is complex, and `test_routes_regressions` pins edge cases. **DEFER**.
- **A-D6** `static_mode/react_source_evaluator.py:284/385/486/676` (`Engine.evaluate`, `call`, `jsx`, `discover_app`). These are the dispatch arms of a deliberate mini-interpreter, in deprecated static mode. **REJECT** (an interpreter is naturally shaped this way).
- **A-D7** Two route systems: `tools/routing/route_discovery.py` (`django_routes:185`, `rails_routes:224`, `next_config:269`) and `framework_route_adapters.py` (`django_routes:569`, `rails_routes:667`, `next_locales:108`) parse the same frameworks into different row shapes (`{route, kind, adapter, source}` vs `{url, template, adapter}`), feeding repo_context and the site model respectively. `agents/crawling_indexing/hreflang_i18n_agent.py:64` `i18n_config` is a third reader of next.config locales. Unifying them changes output contracts. **DEFER**; record it as known duplication in the architecture docs.
- **A-D8** Two manifest-dependency parsers: `tools/repository/framework_detection.py:114` `_deps_from_manifests` and `tools/repository/project_profile.py:29-100` (`_package_json`, `_requirements`, `_toml`, `_line_deps`, `_composer`). The regexes differ (for example go.mod and requirements), so merging would change the detected dependencies and the fingerprint. **DEFER**.
- **A-D9** Five different doc-file regexes: `signal_profile_runner.py:37 DOC_FILES`, `source_index.py:32 DOC_NAMES`, `repository_snapshot.py:38 DOC_NAME`, `framework_route_adapters.py:344 DOC_FILE`, plus two different `DOCS_SITE_MARKERS` (`source_index.py:35` vs `repository_snapshot.py:39`; the former also matches vuepress/theme.config/_config.yml/starlight). Unifying changes which files count as docs. **DEFER**. Low-cost option: rename one `DOCS_SITE_MARKERS` (for example `SNAPSHOT_DOCS_SITE_MARKERS`) so two different patterns no longer share a name.
- **A-D10** Bracket matchers: `structured_data_agent.py:79 balanced` (returns text, no comment handling), `framework_route_adapters.py:175 balanced` (returns an index, comment-aware), `source_index.py:132 SourceIndex.block_end` (handles `=>`), `hreflang_i18n_agent.py:26 _array_after`. Their semantics differ, so they are not real duplicates. **REJECT** merging.
- **A-D11** Thin "Tool"/"Agent" wrapper classes (`FrameworkDetector`, `ProjectProfileTool`, `RepositorySnapshotTool`, `PageInventoryTool`, `KeywordExtractionTool`, `SafeXmlParser`, `AssetProbe`, `HttpProbe`, `InitialResponseParser`, `RuntimeObserver`, `SignalProfileRunner`, `SourceContextBuilder`, `ElementIndexBuilder`, `GapWorkerAgent`, `PageLatencyCheck`). They add little on their own, but they are the `config/tool_mapping.py` registry contract enforced by `tests/test_tool_mapping.py`. **REJECT** removal.
- **A-D12** Layering leaks that cross slices: `tools/http/initial_response.py:6` and `runtime_observation.py:12` import `repo_analysis.evidence.evidence_bundle` (tools → evidence → legacy agents). `repository_constants.REPORT_FILES` and `legacy_llm_extractors/report_contracts.validate_report` are legacy report concepts imported by `sandbox/git/pull_request.py:13-14`. Moving them means editing the sandbox and evidence slices. **DEFER** (A7 removes the part that matters for the main pipeline).
- **A-D13** About 20 inline `text.count('\n', 0, offset) + 1` (for example `framework_route_adapters.py:254, 577, 607, 634, 694, 739, 1054, 1109, 1138, 1394`; `element_index.py:1226, 1321, 1755`; `gap_task_builder.py:40`; `repository_retrieval_tools.py:432`; `canonicals_redirects_agent.py:25 _line`). A shared `line_at(text, offset)` would read better, but it is mechanical churn across big files for a one-liner. **DEFER** (cosmetic).
- **A-D14** Duplicated JSON-file cache read/write in `gap_task_solver.solve:86-99` and `route_adapter_learner.learn_adapter:46-67` (the latter writes `indent=2`). It is small, and the formats differ. **DEFER**.
- **A-D15** `legacy_llm_extractors/page_latency_check.py` is a 19-line wrapper around `observe_runtime`, and its `bundle is None` branch cannot be reached from `EvidenceNode`. Deprecated code. **DEFER** (cosmetic).
- **A-D16** `parsing/source_context.py:143` builds its own tree-sitter parsers (a per-call dict) instead of using `element_index`'s module cache. Unifying them shares parser objects across LangGraph worker threads, and the thread-safety of tree-sitter `Parser` has not been verified. **DEFER**.
- **A-D17** The robots.txt parser is duplicated across stages: `sitemap_robots_agent.parse_robots` vs `onpage/checks/technical/crawlability_check.py:85`. The output shapes differ, and the other copy is outside this slice. **DEFER**.
- **A-D18** `static_mode/static_inventory.py:23 source_files` and `:404 asset_manifest` repeat the same `os.walk` + `SKIP_DIRS` prune. Deprecated static mode. **DEFER**.
- **A-D19** Broad `except Exception`: `gap_task_solver.py:61, 134, 150`, `repository_retrieval_tools.py:61`, `legacy_extraction_workflow.py:94`, `react_source_evaluator.py:688`, `http_probe.py:87`, `script_worker.py:137`. Each sits at a process or LLM boundary, carries a comment saying why, and records or re-raises the error. `asset_probe.probe_asset:146` swallows a broad tuple on purpose ("unsupported stays null"). **REJECT** changes.
- **A-D20** `signal_profile_runner.validate_profile:110, 114` raises a bare `re.error` for bad convention/declaration regexes, while signal regexes raise `ProfileError`. That is inconsistent, but changing it changes the exception type. **DEFER**.
- **A-D21** `legacy_extraction_workflow.py:329` uses a conditional expression for its side effect (`validate_observations(...) if agent else validate_report(...)`), and `code_exploration_agent.py:97` loops over a 1-tuple `('vercel.json',)`. Cosmetic. **DEFER**. They can be folded into A8 if that file is touched anyway.

---

### Modules reviewed

agents/
- `agents/__init__.py`: ok
- `agents/base_agent.py`: ok
- `agents/codebase/__init__.py`: ok
- `agents/codebase/code_exploration_agent.py`: A8, A-D21
- `agents/codebase/keyword_extraction_agent.py`: ok
- `agents/codebase/page_inventory_agent.py`: ok
- `agents/codebase/route_discovery_agent.py`: ok
- `agents/crawling_indexing/__init__.py`: ok
- `agents/crawling_indexing/canonicals_redirects_agent.py`: A5, A8, A-D13
- `agents/crawling_indexing/hreflang_i18n_agent.py`: A-D7, A-D10
- `agents/crawling_indexing/sitemap_robots_agent.py`: A8, A-D17
- `agents/entity_signals/__init__.py`: ok
- `agents/entity_signals/ai_search_readiness_agent.py`: A8
- `agents/entity_signals/brand_entity_signals_agent.py`: ok
- `agents/entity_signals/local_business_presence_agent.py`: ok
- `agents/entity_signals/shareability_link_assets_agent.py`: ok
- `agents/entity_signals/structured_data_agent.py`: A1, A-D10
- `agents/gap_workers/__init__.py`: ok
- `agents/gap_workers/gap_answer_validation.py`: A12
- `agents/gap_workers/gap_result_applier.py`: ok
- `agents/gap_workers/gap_task_builder.py`: A-D13 (`build_tasks` at 56 lines is acceptable)
- `agents/gap_workers/gap_task_prompts.py`: ok
- `agents/gap_workers/gap_task_solver.py`: A-D14, A-D19
- `agents/gap_workers/gap_worker_agent.py`: A-D11
- `agents/gap_workers/route_adapter_learner.py`: A-D14
- `agents/legacy_llm_extractors/__init__.py`: ok
- `agents/legacy_llm_extractors/category_extractor_agent.py`: A1, A-D2
- `agents/legacy_llm_extractors/cross_report_references.py`: ok
- `agents/legacy_llm_extractors/legacy_extraction_workflow.py`: A1, A-D19, A-D21
- `agents/legacy_llm_extractors/observation_verification.py`: A4, A-D3
- `agents/legacy_llm_extractors/page_latency_check.py`: A-D15
- `agents/legacy_llm_extractors/prior_report_handoff.py`: ok
- `agents/legacy_llm_extractors/report_contracts.py`: A-D12
- `agents/legacy_llm_extractors/repository_retrieval_tools.py`: A3, A4, A-D1, A-D19
- `agents/legacy_llm_extractors/sandboxed_script/__init__.py`: ok
- `agents/legacy_llm_extractors/sandboxed_script/script_policy.py`: ok
- `agents/legacy_llm_extractors/sandboxed_script/script_worker.py`: ok (A-D19: the broad except is the worker boundary)
- `agents/legacy_llm_extractors/static_mode/__init__.py`: ok
- `agents/legacy_llm_extractors/static_mode/react_source_evaluator.py`: A-D6, A-D19
- `agents/legacy_llm_extractors/static_mode/static_inventory.py`: A-D18
- `agents/rendering_performance/__init__.py`: ok
- `agents/rendering_performance/client_diagnostics_agent.py`: ok
- `agents/rendering_performance/mobile_parity_agent.py`: ok
- `agents/rendering_performance/performance_assets_agent.py`: ok
- `agents/rendering_performance/rendering_strategy_agent.py`: ok (61 lines, readable)
- `agents/security/__init__.py`: ok
- `agents/security/https_security_headers_agent.py`: ok

tools/
- `tools/__init__.py`: ok
- `tools/content/__init__.py`: ok
- `tools/content/asset_probe.py`: ok (`_dimensions` at 68 lines is a format switch; fine)
- `tools/content/keyword_extraction.py`: ok
- `tools/content/page_inventory.py`: A5, A9
- `tools/http/__init__.py`: ok
- `tools/http/http_probe.py`: A7 (destination)
- `tools/http/initial_response.py`: A-D12
- `tools/http/runtime_observation.py`: A7, A-D12
- `tools/parsing/__init__.py`: ok
- `tools/parsing/element_index.py`: A1, A3, A6, A11, A-D4, A-D13
- `tools/parsing/safe_xml_parser.py`: ok
- `tools/parsing/source_context.py`: A3, A-D16
- `tools/repository/__init__.py`: ok
- `tools/repository/framework_detection.py`: A-D8
- `tools/repository/project_profile.py`: A-D8
- `tools/repository/repository_constants.py`: A1, A-D12
- `tools/repository/repository_snapshot.py`: A13, A-D9
- `tools/repository/source_index.py`: A3, A-D9, A-D10
- `tools/routing/__init__.py`: ok
- `tools/routing/framework_route_adapters.py`: A2, A6, A-D5, A-D7, A-D9, A-D10, A-D13
- `tools/routing/route_discovery.py`: A10, A-D7
- `tools/signal_profiles/__init__.py`: ok
- `tools/signal_profiles/signal_profile_runner.py`: A1, A-D9, A-D20


---

### Audit B: `repo_analysis/` excluding `agents/` and `tools/`

Scope: every `.py` under `src/seo_agents/repo_analysis/` except `agents/**` and `tools/**` (20 files, 7,274 lines).
Method: read every file. Dead code checked by grepping each top-level name across `src/` and `tests/` (AST scan,
then a repo-wide grep including docs). Duplication checked with grep across `src/`. Both bugs were reproduced with
`uv run python` (output quoted below). Nothing in the repo was edited.

Line numbers refer to the current working tree on `refactor/oop-structure`.

### Summary

| Verdict | IDs |
| --- | --- |
| APPROVE (12) | B1, B2, B4, B5, B6, B7, B8, B9, B10, B11, B12, B13 |
| DEFER (bug fixes that change output) | B3, plus the "real fix" halves of B1 and B2 |
| DEFER / REJECT (other) | B14 to B26 |

**Verification for every approved item.** Run `uv run pytest -q -p no:cacheprovider` (781 tests). For B5 to B8, also
take a characterization diff: run `explore_site()` on the golden fixtures (`tests/test_golden_fixtures.py` inputs)
before and after the change, write `site_model/` and `exploration/`, and `diff -r` them with `generated_at`,
`duration_seconds` and `timings` removed. Keep this as a scratch script; do not commit it.

---

### Confirmed bugs

#### B1: `site_model_builder.head_scope_for` always raises `TypeError`, then quietly falls back
- **Where:** `site_model/site_model_builder.py:head_scope_for:537-550`, called from `annotate_scope:534`.
- **What happens:** `head_scope(page, fingerprint, pages)` passes 3 positional arguments to
  `config/framework_head_recipes.py:head_scope(fingerprint)` (line 213), which takes 1. Reproduced:
  `TypeError head_scope() takes 1 positional argument but 3 were given`. The `except Exception: pass` at line 543
  catches it every time, so the local rule at lines 546-550 is the only code that ever runs. Its output is
  `'shared-shell' | 'shared-layout' | 'per-route'`.
- **Would fixing the call change output? Yes.** The shared function returns a different set of values:
  `'per-route' | 'shared-shell' | 'mixed'`. There is no `'shared-layout'`, and it adds `'mixed'` (for unknown and
  MIXED stacks).
  - `output/schema_validation.py` (routes schema) only allows the enum `['shared-shell','shared-layout','per-route']`,
    so `'mixed'` would be reported as a manifest schema error.
  - The shared function decides from the framework fingerprint alone, while the local rule uses the per-page title
    edit scope. A Next site with a shared layout title would flip from `shared-layout` to `per-route`.
  - The value is used in `issue_ranking.build_issues:58` (the `shared_head` issue), in the routes, metadata and
    structured_data shards, and downstream in `site_reports/head_recipes.head_scope:106` and
    `page_context_builder:335`, which feed onpage changes. Tests also pin the current values
    (`tests/test_output_exploration.py:133,140`).
- **Proposed change (now, behavior-preserving):** delete the dead `try/except` (lines 538-545) and keep the local
  rule. Output stays byte-identical because the branch never runs, and the misleading "optional module owned
  elsewhere" comment goes away.
- **Real fix: DEFER.** The two head-scope vocabularies need to be reconciled on purpose, with a schema bump. That
  is a product decision.
- **Risk:** low. **APPROVE** (the deletion only).

#### B2: `ExplorationWriter` `Builder.recipe` always raises `TypeError`, then falls back to the static table
- **Where:** `output/exploration_writer.py:Builder.recipe:322-330`, used by `metadata():341`.
- **What happens:** `head_recipe(self.site.get('framework') or {}, 'title', page)` passes 3 positional arguments to
  `head_recipe(fingerprint)` (line 225). Reproduced: `TypeError head_recipe() takes 1 positional argument but 3 were
  given`. It is swallowed every time, so `metadata.json` `routes[*].recipe` is always the string from the local
  `RECIPES` table (lines 49-71) for the framework.
- **Would fixing the call change output? Yes.** The shared function returns a dict (`framework, recipe, scope,
  mechanism, files, title, ..., notes, alternatives`). `metadata.json` would switch from a string to a large
  object, repeated on every route, which bloats the shards the planner reads (the summary has a token budget).
- **Proposed change (now):** replace the method body with
  `return RECIPES.get(self.framework or '', 'Add per-route tags in the page template <head>.')`.
  The `page` argument stays (or inline the expression at line 341). Output is identical.
- **Real fix: DEFER**, for the same reason as B1.
- **Risk:** low. **APPROVE** (the deletion only).

#### B3: `expand_suggested_instances` never adds a page (the gap feedback loop is a no-op)
- **Where:** `site_model/site_model_workflow.py:expand_suggested_instances:401-436`, called from
  `AssembleStage.__call__:353`.
- **What happens:**
  1. It builds `suggestions` with the key `'urls'` (a list), but `url_manifest.merge_suggested_instances:198-202`
     reads `item.get('url') or item.get('path')`. Every suggestion is skipped (`continue`).
  2. `merge_suggested_instances` returns a tuple `(pages, added)`. The caller treats it as a list of rows
     (`rows = ... or []`) and keeps only `isinstance(row, dict)`. The two elements are lists, so `urls` is always
     an empty set.
  3. The `except (ImportError, TypeError, ValueError, KeyError)` fallback, which would have worked, never runs
     because nothing raises.
  - Reproduced with one template page that has `instances_suggested={'urls': ['/blog/a','/blog/b']}`: the
    function returned `[]`.
  - Net effect: `counts['instances_added']` is never set, and gap-suggested slugs never become pages.
- **Would fixing it change output? Yes.** New `pages/<id>.json` files would appear, plus new `index.json` rows,
  new routes and evidence in the exploration output, and changed coverage counts.
- **Recommendation: DEFER.** This is a behavior change and needs a decision from the user. If the user wants the
  loop: pass `{'url': u, 'route': ..., 'template': ..., 'source': ...}` for each URL, and read
  `merge_suggested_instances(...)[1]` (the `added` rows). Until then, a one-line comment noting it is inert is
  acceptable.
- **Risk:** medium (if fixed).

---

### Approved refactors (behavior-preserving)

#### B4: Remove dead code
Each name below has 0 references in `src/`, `tests/` and `docs/` outside its own definition.
- `measurement/html_summary.py:same_origin:300-302`
- `measurement/html_summary.py:_Summary.src_hint:74-75` (callers use the module-level `source_hint`)
- `measurement/page_renderer.py:render_enabled:290-293`
- `measurement/site_server.py:INSTALL:363` (a lambda table nobody reads)
- `repo_context/repo_context_builder.py:CODE_EXCERPT_LINES:21`
- `site_model/site_model_builder.py:EXTRACTOR_VERSION:35`, `VERIFY_STATES:109`
- `site_model/source_lens.py:HEADING_TEXT_PROPS:43`, `_shift:289-292`
- `site_model/site_model_builder.py:detect_hosting:810`: `HOSTING_FILES[:10]` slices off the last 2 of 12 entries
  (shopify, wordpress), and `HOSTING_FILES` is used nowhere else. Delete those 2 entries and the `[:10]`. The
  result is identical.
- `site_model/site_model_builder.py:run_lighthouse:705-710`: `except ImportError` around `measure_many` is dead
  because `measure_many` exists in `lighthouse_audit.py:186`. Import it next to `measure_performance` at line 689
  and drop the fallback. That makes `measure_performance` unused here; keep the import only if it is still needed.
- **Justification:** less to read, and no false trails.
- **Risk:** low. **APPROVE**

#### B5: Move served-site HTTP probing out of `site_model_builder.py` (IO mixed with model assembly)
- **Where:** `site_model/site_model_builder.py:554-791`. Covers `_host`, `_origin`, `fetch_text` (urllib with a
  custom no-redirect opener and gzip handling), `resolve_canonical_host`, `looks_like_html`, `served_file_state`,
  `live_sitemap_urls`, `probe_site` (62 lines; about 10 network calls) and `PLACEHOLDER_SEGMENT`.
- **Problem:** the 923-line module mixes four jobs: pure model assembly and validation (`verify_edit`,
  `validate_model`, `annotate_scope`, `site_facts`, `planning_index`), network IO (the functions above),
  measurement orchestration (`run_lighthouse`, `run_link_checks`) and file writing (`write_model`). Its own
  docstring calls it "config, page assembly, validators, site facts, writers".
- **Proposed change:** move those functions unchanged into a new `measurement/served_probes.py`, next to the other
  network lenses. In `site_model_builder.py`, add `from ...measurement.served_probes import (...)` re-exports so
  `sm.probe_site` and `sm.live_sitemap_urls` still resolve for `site_model_workflow` and the tests.
- **Test impact:** `tests/test_output_exploration.py:81` patches `sm.resolve_canonical_host` to affect
  `sm.live_sitemap_urls`. After the move the patch target must become `served_probes.resolve_canonical_host`. This
  is the only test edit.
- **Justification:** the builder becomes pure data transforms (easy to unit test). All served-site HTTP lives in
  `measurement/`, which `dependency-rules.md` already names as the external-IO home.
- **Risk:** medium (module move plus one test patch target). **APPROVE**

#### B6: Split `AssembleStage.__call__` (66 lines, 6 jobs)
- **Where:** `site_model/site_model_workflow.py:AssembleStage.__call__:333-398`.
- **Problem:** one method applies gap answers, expands instances, computes simhash and duplicates, merges
  Lighthouse and link health into pages, validates, builds site facts and crawl errors, and writes two output
  trees.
- **Proposed change:** extract three module functions with no logic change:
  - `apply_gap_resolutions(state, by_id, tasks, gap_worker) -> (counts, unresolved)` (lines 343-351)
  - `attach_measurements(model_pages, performance, link_health)` (lines 365-376, including the `_simhash` pop)
  - `crawl_errors(measured, found)` (lines 382-387)
  Keep the call order exactly: simhash, then duplicates, then attach, then validate, then annotate_scope, then
  site_facts.
- **Justification:** the stage reads as a short list of named steps, matching the "keep simple for line-by-line
  review" preference.
- **Risk:** low to medium (ordering). Check with the characterization diff. **APPROVE**

#### B7: Split `issue_ranking.build_issues` (188 lines) into section helpers
- **Where:** `output/issue_ranking.py:build_issues:46-233`.
- **Problem:** one function covers six issue families. The soft-404 recipe string is copied word for word at lines
  89-90 and 100-101.
- **Proposed change:** add `SOFT_404_RECIPE = '...'`. Extract pure helpers that each return a list of issues:
  `_head_issues`, `_rendering_issues`, `_served_issues`, `_page_issues` (keep the `missing()` closure there),
  `_link_issues`, `_image_issues` and `_performance_issues`. Each takes `(pages, site, served, rid, all_routes,
  platform_where)`. `build_issues` concatenates them in today's order, then applies the same final `out.sort(...)`.
  `sort` is stable, so append order decides ties and must not change.
- **Justification:** you can review and extend one issue family without scrolling 190 lines. The edit is
  mechanical.
- **Risk:** low (pure function; `test_output_exploration` covers issues; add the characterization diff of
  `summary.json`). **APPROVE**

#### B8: Split `Attributor.attribute` (198 lines) into per-section methods
- **Where:** `site_model/value_attribution.py:Attributor.attribute:411-608`.
- **Problem:** the longest function in the slice. Head (with a nested `head_value` closure), headings, links,
  images and content blocks are attributed in one body.
- **Proposed change:** pure method extraction:
  `_attribute_head(values, source, summary, method, composition, page_files, page)` (lines 416-484),
  `_attribute_headings` (485-511), `_attribute_links` (512-545), `_attribute_images` (546-587) and
  `_attribute_blocks` (588-606). `attribute()` sets `self.current_*` exactly as now (line 415) and calls them in
  the same order. Order matters because `self.gaps` is appended in call order, and gap task indices depend on it.
- **Do not** remove the `self.current_*` hidden state in this pass (see B22).
- **Risk:** medium (largest body; gap order). Check with the characterization diff, and run
  `tests/test_attribution_links.py`. **APPROVE**

#### B9: `site_server.build_and_serve` (84 lines): extract the preview-server branch; rename a misleading function
- **Where:** `measurement/site_server.py:build_and_serve:566-649`. Preview block at lines 619-649.
  `prebuilt_allowed:496-499`.
- **Problem:** subprocess start, temp log file, readiness wait and cleanup are inlined after the build logic.
  `prebuilt_allowed()` returns a mode string (`'0' | '1' | 'auto'`), not a bool.
- **Proposed change:** move lines 620-646 unchanged into
  `start_preview(manager, preview, package_dir, fingerprint, identity, log, limitations) -> Served | None`.
  Rename `prebuilt_allowed` to `prebuilt_mode` (no references outside this file or in tests).
- **Risk:** low. **APPROVE**

#### B10: Measurement and site-model imports pull in the deprecated legacy package and `langchain_core`
- **Where:** `evidence/evidence_bundle.py:10` imports
  `agents/legacy_llm_extractors/repository_retrieval_tools` (which imports `langchain_core.tools`) at module level.
  `tools/http/runtime_observation.py:12` and `tools/http/initial_response.py:6` import `origin` and
  `resolve_destination` from `evidence_bundle`. `page_renderer`, `site_model_builder` and `probe_site` use
  `runtime_observation`. Verified with `python -X importtime`: importing `runtime_observation` loads
  `legacy_llm_extractors` and `langchain_core`.
- **Problem:** the non-legacy measurement path depends on the deprecated opt-in package. The dependency runs the
  wrong way (tools to evidence to agents.legacy).
- **Proposed change (inside this slice):** move the import of `page_records` and `text_chunk` into
  `query_evidence` (the only user), so importing `evidence_bundle` no longer loads the legacy package. Nothing
  else changes.
- **Better follow-up (tools slice):** move `origin`, `route_pattern` and `resolve_destination` into a small
  `tools/http/url_resolution.py` and re-export them from `evidence_bundle`.
- **Risk:** low. **APPROVE**

#### B11: Unify duplicated constants (identical values)
- `CHROME = {'header','nav','footer','aside'}` is defined 3 times: `measurement/html_summary.py:18`,
  `site_model/source_lens.py:38` and `output/exploration_writer.py:45`. Keep `html_summary.CHROME` (lowest layer).
  `source_lens` imports it, and `exploration_writer` imports it from `source_lens`, the same way
  `site_model_builder` already does. The JS copy in `page_renderer.EXTRACT_JS` stays; it is browser code.
- `value_attribution.py:CMS_STACKS:34` equals `source_lens.py:CMS_FAMILIES:1025` (same 6 strings).
  `value_attribution` already imports from `source_lens`, so import `CMS_FAMILIES` and alias it.
- **Risk:** low. **APPROVE**

#### B12: `source_lens.Context` attributes defined outside `__init__`
- **Where:** `site_model/source_lens.py`. `scope_to_entry:609` reads
  `getattr(ctx, 'entry_components', {})` because the attribute is only set later, in `source_lens():1235`.
  `ctx.shells` is set in `__init__:136` and set again at line 1234 to the same value.
- **Proposed change:** add `self.entry_components = {}` in `__init__`, use `ctx.entry_components.get(...)` at line
  609, and delete the duplicate assignment at line 1234. Output is identical.
- **Risk:** low. **APPROVE**

#### B13: Stale names in docstrings and comments (comments only)
- `output/__init__.py:1` "See `writer.py`" should be `exploration_writer.py`.
- `measurement/html_summary.py:4` `render.py` should be `page_renderer.py`.
- `measurement/page_renderer.py:4-5,33`: `tools/http_probe.py`, `dom.summarize_html` and `dom.py` should be
  `tools/http/http_probe.py` (the worker used by `runtime_observation`) and `html_summary.summarize_html`.
- `site_model/source_lens.py:17` `attribution.py` should be `value_attribution.py`.
- `repo_context/repo_context_builder.py:156` `pipeline.explore_codebase` should be
  `repo_analysis.explore_codebase`.
- `output/exploration_writer.py:build_exploration:526` says it returns "manifest-without-files"; it actually
  returns `builder`.
- **Do NOT change** the string `'lens agreement (attribution.py)'` in `site_model_builder.validate_model:454`. It is
  emitted into `site.json` (output JSON).
- **Risk:** none. **APPROVE**

---

### Deferred or rejected

#### B14: Unused parameters. DEFER (low value, signature churn)
These are internal-only callers, but the cleanup saves nothing meaningful:
- `run_link_checks(base_url, pages, measured)`: `measured` is unused (`site_model_builder.py:713`).
- `value_attribution.link_kind(href, resolved, page, own_hosts)`: `resolved` and `page` are unused (line 660).
- `Attributor.unresolved(..., fallback=None)` (line 255).
- `apply_metadata(..., head)`: `head` is only passed down recursively (`source_lens.py:935`).
- `asset_for` candidate `re.sub(r'^static/','static/',clean)` is a no-op duplicate of `clean`
  (`source_lens.py:844`).

#### B15: Near-duplicate `norm()` helpers. DEFER
- `site_model_builder.norm:207` uses `str(value)`, so `None` becomes `'none'`.
- `value_attribution.norm:63` uses `str(value or '')`, so `None` and `0` become `''`.
- `html_summary.norm:31` does whitespace only, with no unescape or casefold.
I traced the current callers, and `None` never reaches the builder's `norm`, so merging is probably safe. The gain
is 3 lines and the risk is not zero.

#### B16: Look-alike helpers with different semantics. REJECT merging
Merging any of these changes output:
- `source_lens.link_kind:821` adds a `'resource'` kind and accepts any scheme.
- `value_attribution.link_kind:660` handles http(s) only.
- `exploration_writer.Builder.link_kind:253` uses a different vocabulary: `js-only/anchor/contact`.
- `source_lens.edit_of:62` is not the same as `value_attribution.element_edit:45` (the latter filters falsy
  extras and handles spans differently).
- The inline kind mapping in `Attributor.search:143` differs from `data_kind:651` (no `edit_kind`, `md`, or `po`
  handling).
At most, rename them for clarity in a later pass.

#### B17: Two keyword extractors. REJECT
- `site_model_builder.keyword_profile:313` has its own regex, `STOPWORDS`, 12 terms, and reads title plus H1-H2.
- `exploration_writer.Builder.keywords:374` has its own regex, the larger `STOP` list, 20 terms, and reads
  description plus all headings.
They feed different files (`pages/*.json` and `keywords.json`). Merging changes output.

#### B18: Three definitions of "SPA / shared shell". DEFER
- `source_lens.SPA_FAMILIES:1024`
- `site_model_builder.is_spa:464`
- `config/framework_head_recipes.SHARED_SHELL`
They are deliberately not equal, and each drives a different decision (add-target scope, shell detection, recipe).
Reconcile them together with the real fix for B1 and B2.

#### B19: Long functions in `source_lens.py` (80 to 83 lines). DEFER
`resolve_expr:355` (ordered resolution ladder), `extract_page:648`, `head_fields:854` (keeps the
`offer`/`best` ranking closure), `apply_metadata:935`, `add_location:1085` (per-framework dispatch). Each is a
single ordered algorithm where the order of branches is the behavior. Splitting them buys little and the
regression risk is high. Revisit only with golden diffs per framework fixture.

#### B20: `url_manifest.build_manifest` (102 lines, nested `add` closure). DEFER
The union order and first-wins template assignment are semantic. Same reasoning as B19.

#### B21: `evidence_bundle.build_evidence` (135 lines). DEFER
It belongs to the deprecated legacy path (opt-in `--with-llm-agents`). Do not invest beyond B10.

#### B22: `Attributor` hidden state (`current_composition`, `current_page_files`, `current_attr`). DEFER
- `attribute()` sets them, and `decide()`, `unresolved()` and `composed()` read them implicitly.
- `head_value` sets `current_attr` after calling `search` and resets it afterwards. That is fragile, but making the
  parameters explicit touches about 8 call sites, including gap workers in `agents/` (another slice).
Do it after B8 if wanted.

#### B23: Broad `except Exception`. REJECT changes (except B1/B2)
Reviewed every one in the slice:
- Intentional and logged: `repo_analysis.py:225`, `site_model_workflow.py:102` and `:503`.
- Intentional and documented: `url_manifest.py:128` and `site_model_builder.py:675` (bad sitemap XML is a gap),
  `site_server.py:264` (not ready yet), `page_renderer.py:145/154/238` (pool must answer; best-effort close),
  `link_checker.py:53`.
Only B1 and B2 hide a real defect.

#### B24: Thin tool-wrapper classes. REJECT removal
`SiteModelBuilder`, `IssueRanker`, `ExplorationWriter`, `HtmlSummarizer`, `PageRenderer`, `LighthouseAuditor`,
`LinkChecker`, `SiteServer`, `UrlManifestBuilder`, `SourceLens`, `Attributor`, `RepoContextBuilder` and
`EvidenceBundleBuilder` are registered in `config/tool_mapping.py` as public `'module:Class'` names. Keep them.

#### B25: `head_fields` calls `add_location()` up to 3 times (`source_lens.py:927-931`). REJECT dedup
Each call returns a fresh dict. `annotate_scope` and `validate_model` later mutate edits in place (`scope`,
`shared_by`, `verify`, and the `line` of an `add` edit). Sharing one dict would couple `add_target`,
`title.edit` and `description.edit` and could change output.

#### B26: `tools/http` imports from `evidence/`. DEFER to the tools-slice audit
Covered by the follow-up in B10.

#### Also noted (no action)
- `site_model_builder.grounding_issue:201` is "back-compatible" and only used by `tests/test_site_model.py`. Keep it
  (public API).
- `AttributionStage` closes `served` in `finally` (line 298), and `run_site_graph:527` closes it again.
  `Served.close` is idempotent, so this is fine.
- `explore_codebase` (`repo_analysis.py:120`) is used by tests and `repo_context`. Keep it.

---

### Suggested order
1. Deletions only: B4, B13, B1-delete, B2-delete.
2. Constants and init: B11, B12, B10.
3. Mechanical extractions with the characterization diff: B7, then B6, then B9.
4. Module move: B5 (one test patch-target edit).
5. B8 last (largest).
Commit after each step. Each step must leave all 781 tests green and produce an empty golden diff.

---

### Modules reviewed
- `repo_analysis/__init__.py`: docstring only. OK.
- `repo_analysis/__main__.py`: 3-line entry. OK.
- `repo_analysis/cli.py`: plain argparse into `repo_analysis()`. OK.
- `repo_analysis/repo_analysis.py`: clear linear LangGraph. The broad except at line 225 is intentional and
  logged. OK.
- `site_model/__init__.py`: empty. OK.
- `site_model/site_model_builder.py`: mixed responsibilities. Has bug B1; HTTP IO to move (B5); dead constants and
  hosting entries (B4).
- `site_model/site_model_workflow.py`: has bug B3 (dead feedback loop); `AssembleStage` should be split (B6).
  Otherwise clean.
- `site_model/source_lens.py`: dense but cohesive. Dead `_shift` and `HEADING_TEXT_PROPS` (B4); `Context` init
  (B12); stale doc (B13). Long functions deferred (B19).
- `site_model/value_attribution.py`: `attribute()` too long (B8); duplicated CMS set (B11); hidden state (B22,
  deferred).
- `site_model/url_manifest.py`: OK. `build_manifest` is long but order-sensitive (B20, deferred).
- `measurement/__init__.py`: empty. OK.
- `measurement/site_server.py`: `build_and_serve` should be split, and `prebuilt_allowed` renamed (B9); dead
  `INSTALL` (B4). Safety logic is sound.
- `measurement/page_renderer.py`: browser pool is sound. Dead `render_enabled` (B4); stale doc (B13).
- `measurement/html_summary.py`: OK. Dead `same_origin` and `_Summary.src_hint` (B4); `CHROME` home (B11); stale
  doc (B13).
- `measurement/lighthouse_audit.py`: clean. CLI/PSI/CrUX are well isolated. OK.
- `measurement/link_checker.py`: clean. OK.
- `output/__init__.py`: stale docstring (B13).
- `output/exploration_writer.py`: has bug B2; duplicate `CHROME` (B11); docstring fix (B13). Otherwise OK.
- `output/issue_ranking.py`: `build_issues` should be split, and the duplicate soft-404 recipe removed (B7).
- `output/schema_validation.py`: clean. Note that its routes `head_scope` enum pins the B1 behavior. OK.
- `evidence/__init__.py`: empty. OK.
- `evidence/evidence_bundle.py`: legacy. Its module-level import drags in the legacy package and `langchain` (B10);
  `build_evidence` long (B21, deferred).
- `evidence/inspect_evidence_cli.py`: read-only CLI, tested. OK.
- `repo_context/__init__.py`: empty. OK.
- `repo_context/repo_context_builder.py`: OK. Dead `CODE_EXCERPT_LINES` (B4); stale docstring (B13).


---

### Audit C: `onpage/**` + `site_reports/**`

Scope: every `.py` under `src/seo_agents/onpage/` (61 files, ~9.7k lines) and `src/seo_agents/site_reports/` (4 files, ~1.05k lines).
Method: read the core modules in full (onpage_analysis, checks framework, the long checks, output, studio orchestration),
ran an AST inventory of function length and duplicate names/bodies across all of `src/`, and grep-verified callers in `src/` + `tests/`.
Constraint: changes must preserve behaviour, public APIs, prompts, output JSON and the `config/tool_mapping.py` registry
(`tests/test_tool_mapping.py` resolves every `'module:Class'`). Tests import `check_structured_data`, `check_questions`,
`check_fact_check`, `merge_site_inputs`, `url_prefix`, `analyze`, `extract`, `publish`, `rules.shingles`, `ops`, `render`, `v`
by name, so any helper that moves keeps its old name importable at its old location.

### Check framework: is the contract consistent?

Yes, mostly. All 21 checks in `checks/checklist.py:CHECKS`:
- subclass `OnpageCheck` and declare `name / skill / uses_model / depends_on` explicitly,
- implement `run()` as a one-line delegate to a module-level `check_<x>(ctx, prior, writer)` function,
- return `check_helpers.result(...)` and build every change/advice/input through `change_operations`
  (`make_change`, `advice`, `client_input`). No check builds a change dict by hand.

Inconsistencies (small):
1. Shared helpers live in individual check modules, so checks import other checks:
   `technical_check.platform_change` is imported by security, performance, crawlability and qa, and lazily by indexability;
   `security_check.headers_where` is imported by performance and lazily by indexability. `technical_check` imports
   `indexability_check`, which is why indexability needs the lazy `_platform_change` / `_headers_where` shims
   (`indexability_check.py:212-219`). See C1.
2. `CheckNode.run_page` (`onpage_analysis.py:122`) gates on the global `checklist.DEPENDS`, not on `self.check.depends_on`.
   That only matters for a custom `checks=` tuple, but it is a hidden second source of truth. See C2.
3. `check_qa` (`qa_consolidation_check.py:170`) and `write_outputs` (`onpage_output_writer.py:81`) also iterate the global
   `CHECKS`, not the workflow's `self.checks` (DEFER, C-D6).
4. `run()` passes `prior or {}` in 12 checks and plain `prior` in 9. `CheckNode` always passes a dict, so this is noise (REJECT, C-D17).
5. Several checks read `plan_of(prior)` / `intent_of(prior)` without declaring the dependency (social_meta,
   structured_data, head_hygiene). That's deliberate: they fall back to current page values and still run when the model
   checks failed. Keep it.

---

### Approved findings (worth doing now: behaviour-preserving and covered by the existing 781 tests)

#### C1: Move the shared change builders out of individual checks (removes the import cycle)
- Where: `checks/technical/technical_check.py:platform_change:18`; `checks/technical/security_check.py:headers_where:35` + `HEADERS_WHERE:20`;
  lazy shims `checks/technical/indexability_check.py:_platform_change:212`, `_headers_where:217`; importers at
  `security_check.py:16`, `performance_check.py:14-15`, `crawlability_check.py:19`, `qa_consolidation_check.py:18`.
- Problem: a generic "site-scoped platform_config change" builder and a hosting lookup table sit inside two specific checks.
  Five checks depend on `technical_check` for it, and there's a real import cycle (technical -> indexability -> technical), which is
  why lazy-import shims exist.
- Change: move `platform_change` to `checks/check_helpers.py`. Move `HEADERS_WHERE` + `headers_where` to
  `site_reports/head_recipes.py`, next to the identical-kind tables `REDIRECT_WHERE` and `SOFT_404_WHERE`. Import them directly
  everywhere and delete the two shims. Keep `from ...check_helpers import platform_change` re-exported in `technical_check`
  and `headers_where` in `security_check` for one release (no test imports them; grep-verified).
- Justification: removes 2 lazy imports and 6 check->check imports, and puts the code next to its siblings.
- Risk: low (pure move; identical bodies). APPROVE.

#### C2: `CheckNode` should gate on its own check's `depends_on`
- Where: `onpage/onpage_analysis.py:CheckNode.run_page:122`; `checks/checklist.py:DEPENDS:55`.
- Problem: there are two sources of truth. `OnpageAnalysisWorkflow(checks=...)` accepts a custom tuple, but dependency gating
  still reads the global `DEPENDS` built from `CHECKS`.
- Change: `blocked = [d for d in self.check.depends_on if ...]`. Then drop `DEPENDS` (its only user) and update the one
  mention in `docs/architecture/overview.md:105`.
- Justification: the check object already carries the data, and this removes one module-level derived constant.
- Risk: low (with the default `CHECKS`, the result is the same list). APPROVE.

#### C3: Remove dead code (each item grep-verified: no callers in `src/` or `tests/`)
- `validation/content_policy.py:ContentPolicy:78`: staticmethod facade that isn't in `tool_mapping` and has no references.
- `site_reports/head_recipes.py:OnpageHeadRecipes:177`: same.
- `validation/content_policy.py:OPS:69`, `STATUSES:70`, `SCOPES:71`: unused (the schema is documented in the `change_operations` docstring).
- `output/site_level_builder.py:served_as_spa_html:55`: never called.
- `content_studio/competitor_research.py:clean_keyword:141`: never called (and `import re` becomes unused there).
- `structured_data/schema_facts.py:FAQ_HEADING:52`: never used.
- `onpage_analysis.py:59`: the `selectable` import is kept with `# noqa: F401` but nobody imports it from `onpage_analysis`
  (all users import from `site_reports.exploration_reports`). Drop `selectable` and the noqa.
- `checks/on_page/keyword_plan_check.py:contains_query:20`: a pass-through to `v.contains_query`. Call `v.contains_query` directly.
- Risk: low. APPROVE. (Keep `OnpageCheck.model_settings` / `.tools`; see C-D15.)

#### C4: Collapse helpers that are copied verbatim
- `content_studio/article_publisher.py:human_date:62` == `content_studio/article_renderer.py:human_date:36` (identical AST).
  Import it from `article_renderer`.
- `checks/on_page/page_plan_check.py:shingles:25` == `content_studio/article_rules.py:shingles:254` (identical body; one has
  default `n=8`). Put `shingles(text, n=8)` in `validation/content_validators.py` (both already import it as `v`). Keep
  `article_rules.shingles` as a re-export: `tests/test_onpage_content.py:325` and `article_writer.py:16` import it from there.
- `structured_data/schema_facts.py:LOGOISH:17` == `site_reports/page_context_builder.py:LOGOISH:19` (same regex).
  `schema_facts` should import it from `page_context_builder` (onpage -> site_reports is allowed).
- `checks/technical/indexability_check.py:bare_host:222` and `checks/technical/link_hygiene_check.py:bare_host:33` are
  equivalent (`re.sub('^www\.')` vs `.removeprefix('www.')`, both after `.lower()`). Keep one in `check_helpers.py`.
  Optional: `security_check.py:bare:65` too (its only inputs come from `host_of()`, which already lowercases).
- Risk: low. APPROVE.

#### C5: `qa_consolidation_check.outcome` duplicates `change_state`
- Where: `checks/qa_consolidation_check.py:outcome:22` and `change_state:69`. They have the same proposed/blocked/needs_input ladder.
- Change: `def outcome(changes, *fields): return change_state([c for c in changes if c['field'].startswith(fields)])`.
- Risk: low (same loop, same order). APPROVE.

#### C6: Two JSON string walkers with only the skip-set differing
- Where: `checks/qa_consolidation_check.py:_texts:34` and `checks/on_page/fact_check_freshness_check.py:_strings:30`.
- Change: one `strings_in(obj, skip=frozenset())` generator in `check_helpers.py`. Each caller passes its own key set
  (qa: `{'src','href','@id','@type','@context','url','sameAs'}`; fact_check: `SKIP_STRING_KEYS`).
- Risk: low. APPROVE. (`exploration_reports.flatten_strings` is different: it cleans, adds numbers and has a depth cap. Leave it.)

#### C7: One response-header accessor for the checks
- Where: `checks/technical/security_check.py:page_headers:39`, and the same three lines inlined in
  `checks/technical/performance_check.py:header_findings:175-177`.
- Change: move `page_headers(ctx)` (lowercased dict) to `check_helpers.py` and use it in both places.
- Note: `indexability_check.header_robots_text:69` and `technical_check.check_technical:223` read headers without
  lowercasing. Leave them alone for now (C-D4).
- Risk: low. APPROVE.

#### C8: Name the "site-wide items are emitted once" predicate
- Where: `ctx.get('site_items_owner', ctx.get('is_home'))` appears in `head_hygiene_check.py:112`, `security_check.py:133`,
  `performance_check.py:204`, `technical_check.py:273`.
- Change: `owns_site_items(ctx)` in `check_helpers.py` with exactly that body. Leave
  `crawlability_check.emits_site_items:70` as is (it has a richer fallback when the key is absent). Add a one-line docstring
  saying why the two differ.
- Risk: low. APPROVE.

#### C9: Duplicate broken-link change builder in `accessibility_check`
- Where: `checks/on_page/accessibility_check.py:check_accessibility:45-48` and `:50-54`. The same `make_change(... 'links.broken' ...)`
  and the same `status not in (401, 403, 429, 999)` test are written twice: once for unnamed links (inside loop 1),
  once for named links (loop 2).
- Change: `is_broken(status)` + `broken_link_change(ctx, link)` helpers, still called from the same two places so change order is unchanged.
- Risk: low. APPROVE.

#### C10: Split `check_page_plan`'s 110-line `validate` closure
- Where: `checks/on_page/page_plan_check.py:check_page_plan:104` (155 lines). Its nested `validate:141` mixes head-text,
  outline, sections, FAQ, fact-slot, repetition and keyword rules.
- Change: move each block to a module-level function taking an explicit small context (`corpus`, `urls`, `by_hid`,
  `by_sid`, `others`, ...), for example `validate_head(a, ...)`, `validate_outline(a, ...)`, `validate_sections(a, ...) -> units`,
  `validate_faq(a, ...)`, `check_fact_slots(a, fact_ids)`, `check_repetition(units)`. `validate` then calls them in the current order.
- Justification: the longest model-validator in the stage becomes readable and each rule block can be tested on its own.
- Risk: medium. The repair loop feeds the first raised message back to the model, so the order of checks and every message
  string must stay exactly the same. Do a pure cut/paste and check it against `tests/test_onpage*.py`. APPROVE.

#### C11: Split `check_structured_data` (211 lines)
- Where: `checks/technical/structured_data_check.py:check_structured_data:139`.
- Problem: one function does entity choice, main-entity selection per page kind, page/site nodes, FAQ/HowTo/video,
  pruning, an existing-markup diff (nested `type_list` + an inline graph walk) and the input dedup.
- Change: extract pure helpers that keep the shared `ask()` collector passed explicitly:
  `entity_node(ctx, entity_type, id_of, name, ask, notes) -> (entity, extra_nodes)`,
  `main_entity_nodes(ctx, prior, schema_kind, ..., ask, notes) -> (graph, main_entity)`,
  `type_list(row)` (module level), `generated_types(data)` (the stack walk), and
  `unique_inputs(inputs, change_id)`.
- Risk: medium (big function), but `tests/test_structured_data.py` drives it directly. APPROVE.

#### C12: Split `check_head_hygiene` (108 lines)
- Where: `checks/on_page/head_hygiene_check.py:check_head_hygiene:95`.
- Change: `title_findings(...)`, `description_findings(...)`, `meta_tag_findings(...)` that append to the same `note`/`changes`.
  The function body becomes setup + 3 calls + `result`.
- Risk: low. APPROVE.

#### C13: Split `build_site` (95 lines) and make its mutation explicit
- Where: `output/site_level_builder.py:build_site:112`.
- Problem: one function (a) mutates the per-page QA changes in place (sets `needs_input` / `conflicts_with` on duplicates),
  (b) merges platform changes, (c) builds topic clusters, and (d) builds the robots/sitemap/llms.txt file changes.
- Change: `mark_duplicate_conflicts(per_page, dupes)` (with a docstring stating that it mutates), `merge_platform_changes(...)`,
  `topic_clusters(...)`, `site_file_changes(...)`. Keep the returned dict and key order identical, including the always-empty
  `client_inputs` and the unused `run_date` parameter (public signature via `SiteLevelBuilder.build`).
- Risk: low. APPROVE.

#### C14: Extract the per-page record/row builders in `write_outputs`
- Where: `output/onpage_output_writer.py:write_outputs:78` (73 lines of record building and file IO mixed together).
- Change: `page_record(page_id, ctx, page_results, order)` and `page_row(page_id, ctx, page_results, qa, order)` as pure
  functions. The loop then only dumps files. JSON content and key order stay unchanged.
- Risk: low. APPROVE.

#### C15: Split `ArticleValidator.__call__` (135 lines)
- Where: `content_studio/article_writer.py:ArticleValidator.__call__:144`.
- Change: same approach as C10, with methods `_head(a, units)`, `_sections(a, units) -> (counts, slots)`, `_faq(a, units, slots)`,
  `_questions(slots)`, `_body_and_links(a, units)`, `_tags_and_link_from(a)`, `_finish(a, units, hrefs, total)`. Keep the current
  order of the raises.
- Risk: medium (repair-loop messages, as in C10). APPROVE.

#### C16: `check_helpers.add_target` reaches into another module's import
- Where: `checks/check_helpers.py:add_target:117`: `ops.recipes.is_shell_file(...)` uses `change_operations`' private import alias.
- Change: `from seo_agents.site_reports.head_recipes import is_shell_file` and call it directly.
- Risk: low. APPROVE.

---

### Deferred or rejected

- C-D1: Two robots.txt parsers. `crawlability_check.parse_robots:85` / `_group_for` / `bot_policy` vs
  `indexability_check.robots_rules:125` / `robots_allows:158`. Their group semantics differ (crawlability resets the agent run on an
  unknown directive and records malformed/unknown lines; indexability does neither), so merging would change findings.
  DEFER. A later pure move of both into `checks/technical/robots_txt.py` (no logic change) would be fine.
- C-D2: `technical_check` imports robots-directive helpers from `indexability_check:15`. After C1 this is a plain one-way import.
  Moving `robots_directives` / `page_noindex` / `is_noindex` into a small `robots_directives.py` is optional. DEFER.
- C-D3: Three different local/preview host lists: `technical_check.LOCAL_HOST:26`, `indexability_check.PREVIEW_HOSTS:25`,
  `page_context_builder.LOCAL_HOST:115` / `PREVIEW_HOST:130` (adds herokuapp and 127.x.x.x). The context already exposes
  `origin_is_local` / `origin_is_preview`, but the checks test other URLs (canonical host, served host) against narrower
  lists, so unifying would change results. DEFER, and flag it to the owner as a likely latent inconsistency.
- C-D4: Case-sensitive header reads: `indexability_check.header_robots_text:69` (`x-robots-tag`) and
  `technical_check.check_technical:223` (`content-language`) don't lowercase keys. Security and performance do.
  Exploration lowercases at the source (`repo_analysis/tools/http/http_probe.py:38`), so it's harmless today, but
  switching to `page_headers()` (C7) changes behaviour for mixed-case fixtures. DEFER (needs a test decision).
- C-D5: About 7 URL-path normalisers with subtly different rules (query, fragment, scheme-relative handling):
  `indexability.path_of:193`, `link_hygiene.path_of:69`, `page_context_builder._path_of:213` / `_site_path:289`,
  `exploration_reports._url_key:87`, `schema_facts._path:510`, `hreflang.norm:78`. Also `www.`-stripping host helpers in
  `competitor_research.domain:27`, `competitor_fetcher.SerpSource.fallback:195`, `accessibility_check.link_name:22`,
  `page_context_builder._host_of:188`. Merging them is a behaviour change per call site. DEFER. Rejected as a single sweep.
- C-D6: `check_qa` (`qa_consolidation_check.py:170`, lazy import to break a cycle), `fact_check_freshness_check`
  (same lazy import; added in review 2) and `write_outputs` (`:81`) iterate the
  global `CHECKS`. Passing the workflow's check order through state would be cleaner but touches state shape. DEFER.
- C-D7: Results are mutated in place downstream. `check_qa:179` writes `change['serves']` into earlier checks' change dicts,
  and `build_site` rewrites QA changes (C13 documents that). Copying would change object identity that later
  stages rely on. DEFER.
- C-D8: `site_level_builder.served_state:30` vs `crawlability_check._state:39`. Similar classifiers, but they recognise different keys and
  statuses (redirect/error, `status_code`). DEFER.
- C-D9: Broad `except Exception`:
  - `onpage_analysis.py:129`, `:167`, `:198`: intentional per-page/per-stage isolation, recorded in the output. Keep (REJECT change).
  - `competitor_fetcher.py:93`, `:113`, `:193`, `:208`, `:223`; `content_studio.py:90`, `:124`, `:142`; `html_extractor.py:182`:
    network and optional-stage isolation, errors surfaced in the output. Keep.
  - `writer/content_writer.py:skill_ladder:79` and `structured:104`, `site_reports/head_recipes.py:88`, `:118`,
    `content_studio.market_of:51`, `output/onpage_output_writer.model_info:60`: these wrap in-repo imports/calls and silently fall back, so they
    can hide real bugs. Narrowing them is a behaviour change. DEFER. Narrowing to the expected exception types is a good candidate
    once failures are logged.
- C-D10: Staticmethod facade classes (`ContentValidators`, `ChangeOperations`, `PagePreviewRenderer`, `ArticleRules`,
  `ArticleRenderer`, `ArticleFactChecker`, `HtmlContentExtractor`, `CompetitorPatternAnalyzer`, `ArticlePublisher`, ...)
  only exist so `config/tool_mapping.py` can name a class. Removing them breaks the tested registry contract. REJECT
  (only the unregistered ones go, in C3).
- C-D11: `writer/content_writer.py` duplicates `keyword_research/generation/llm_writer.py`: `principle_sections`, `load_skill`,
  `skill_ladder` and `default_factory` have parallel shapes. That's cross-slice; hand it to the keyword_research auditor. DEFER.
- C-D12: `content_studio/article_writer.py:ArticleWriter.write:306` silently replaces the injected writer with a new
  `ContentWriter(writer.factory, writer.tier, 4)` when `attempts < 4`. That's hidden type coupling (a fake writer without
  `.factory` would break). Changing it alters retry behaviour. DEFER (document it in the docstring now).
- C-D13: Content-studio site changes (`content_studio.site_changes:154`) use their own dict shape (`type`/`page`), not
  `make_change`. That's the articles output contract. REJECT.
- C-D14: External IO inside the feature package: `content_studio/competitor_fetcher.py` (httpx, DuckDuckGo HTML) and
  `output/pr_publisher.py` (git subprocess). `docs/architecture/dependency-rules.md` says git lives in `sandbox/git/` and
  doesn't list competitor fetching. Moving the code is a boundary change. DEFER. A doc-only correction listing both is safe.
- C-D15: `checks/base_check.py:model_settings:24` and `tools:28` have no callers. They document the check-to-config link, and
  removing them changes a public base class. DEFER.
- C-D16: Long but cohesive, leave as is: `structured_data/schema_rules._check_node:165` (a linear per-type rule list; a dispatch
  table would add indirection), `site_reports/page_context_builder.build_context:328` (a single dict assembly),
  `checks/technical/link_hygiene_check.check_link_hygiene:130`, `technical_check.check_technical:208`,
  `media_links_check.check_media_links:33`, `heading_structure_check.check_heading_structure:62`. Follow the C12-style split only if
  they're touched for other reasons. DEFER.
- C-D17: `prior or {}` inconsistency, repeated `uses_model = False` / `depends_on = ()` class attributes, and the `note = lambda`
  advice adapters. These are explicit and harmless. REJECT.
- C-D18: Same names with different meanings across modules: `squash` (returns `''` vs the input for non-str), `absolute`
  (social: keep data:/no quote, vs schema: quote + None), `number`, `path_of`, `norm`, `duplicates`, `inline`/`json_ld` (HTML vs
  Markdown), and `AGGREGATORS` (UGC platforms in `competitor_fetcher.py:162` vs review marketplaces in `metrics_compute`).
  Renaming touches imports and tests for little gain. DEFER. They don't share bodies, so they aren't duplicates.
- C-D19: `link_hygiene_check.path_of:70` and `is_internal:52` wrap `safe_split()` in `try/except ValueError`, but
  `safe_split` never raises, so those branches are unreachable. Trivial, but it's exactly the sort of thing a
  reviewer flags. DEFER (fold into any C4 touch of that file).
- C-D20: `CompetitorResearchNode.__call__:161` sets `self.research.run_date` on the injected collaborator (shared mutable
  state across runs). It's harmless in a single run. DEFER.

---

### Modules reviewed

onpage/
- `__init__.py`: OK (public API re-exports).
- `__main__.py`: OK (CLI; env cleanup is reasonable).
- `onpage_analysis.py`: C2, C3 (noqa re-export); broad excepts justified (C-D9); C-D6, C-D20.
- `checks/__init__.py`, `checks/on_page/__init__.py`, `checks/technical/__init__.py`: empty, OK.
- `checks/base_check.py`: OK; unused properties (C-D15).
- `checks/check_helpers.py`: C16; target home for C1, C4, C6, C7, C8.
- `checks/checklist.py`: OK; `DEPENDS` goes away with C2.
- `checks/qa_consolidation_check.py`: C5, C6; C-D6, C-D7.
- `checks/on_page/accessibility_check.py`: C9.
- `checks/on_page/content_quality_check.py`: OK (81-line main is acceptable); `number` name clash (C-D18).
- `checks/on_page/eeat_advice_check.py`: OK.
- `checks/on_page/fact_check_freshness_check.py`: C6.
- `checks/on_page/head_hygiene_check.py`: C8, C12.
- `checks/on_page/heading_structure_check.py`: OK; C-D16.
- `checks/on_page/keyword_plan_check.py`: C3 (wrapper).
- `checks/on_page/media_links_check.py`: OK; C-D16.
- `checks/on_page/page_plan_check.py`: C4 (shingles), C10.
- `checks/on_page/search_intent_check.py`: OK (validator closure ~45 lines, fine).
- `checks/on_page/social_meta_check.py`: OK; C-D18 (`absolute`/`squash`).
- `checks/technical/crawlability_check.py`: C1 (import); C-D1, C-D8.
- `checks/technical/hreflang_i18n_check.py`: OK; C-D5 (`norm`).
- `checks/technical/indexability_check.py`: C1 (shims), C4 (bare_host); C-D1, C-D3, C-D4, C-D5.
- `checks/technical/link_hygiene_check.py`: C4 (bare_host); C-D16, C-D19.
- `checks/technical/media_technical_check.py`: OK.
- `checks/technical/performance_check.py`: C1 (import), C7, C8.
- `checks/technical/security_check.py`: C1 (headers_where), C7, C8.
- `checks/technical/structured_data_check.py`: C11.
- `checks/technical/technical_check.py`: C1 (platform_change source), C8; C-D2, C-D3, C-D4.
- `changes/__init__.py`: empty, OK.
- `changes/change_operations.py`: OK (clear schema owner; candidate home for nothing new). C-D10 facade.
- `changes/page_preview_renderer.py`: OK; C-D10, C-D18 (`inline`/`json_ld`).
- `validation/__init__.py`: empty, OK.
- `validation/content_policy.py`: C3 (ContentPolicy, OPS/STATUSES/SCOPES).
- `validation/content_validators.py`: OK; target home for `shingles` (C4); C-D10 facade.
- `writer/__init__.py`: empty, OK.
- `writer/content_writer.py`: OK; C-D9 (broad excepts), C-D11 (duplicated with keyword_research llm_writer).
- `output/__init__.py`: empty, OK.
- `output/onpage_output_writer.py`: C14; C-D6; C-D9 (`model_info`).
- `output/pr_publisher.py`: OK as code; C-D14 (git in onpage vs docs).
- `output/site_level_builder.py`: C3 (served_as_spa_html), C13; C-D8.
- `structured_data/__init__.py`: OK.
- `structured_data/schema_facts.py`: C3 (FAQ_HEADING), C4 (LOGOISH); C-D18 (`absolute`).
- `structured_data/schema_nodes.py`: OK (small pure node builders).
- `structured_data/schema_rules.py`: OK; C-D16 (`_check_node` long but linear).
- `content_studio/__init__.py`: empty, OK.
- `content_studio/article_fact_check.py`: OK.
- `content_studio/article_planner.py`: OK (`check_plan` 50 lines, fine).
- `content_studio/article_publisher.py`: C4 (human_date); file IO + CLI in one small module is fine.
- `content_studio/article_renderer.py`: C4 (human_date canonical copy); C-D18.
- `content_studio/article_rules.py`: C4 (shingles re-export).
- `content_studio/article_writer.py`: C15; C-D12.
- `content_studio/competitor_analyzer.py`: OK.
- `content_studio/competitor_fetcher.py`: OK; C-D9 (justified), C-D14, C-D18 (`AGGREGATORS`).
- `content_studio/competitor_research.py`: C3 (clean_keyword); C-D5 (`domain`).
- `content_studio/content_studio.py`: OK (orchestration, isolation excepts justified); C-D9 (`market_of`), C-D13.
- `content_studio/html_extractor.py`: OK (best-effort parse is documented).

site_reports/
- `__init__.py`: OK.
- `exploration_reports.py`: OK (clean loader + pure accessors); C-D5 (`_url_key`).
- `head_recipes.py`: C3 (OnpageHeadRecipes); receives `HEADERS_WHERE` in C1; C-D9 (fallback excepts).
- `page_context_builder.py`: OK (`build_context` is cohesive, C-D16); shares LOGOISH (C4); C-D3, C-D5.


---

### Audit K: keyword_research, infrastructure, config, runtime, sandbox, entry points

Scope: 68 `.py` files (listed at the end), plus a look at `scripts/` and `pyproject.toml`. Every finding was checked
with grep across `src/` and `tests/`. Line numbers are relative to `src/seo_agents/`.

Overall: this slice is in good shape. The adapters live in `infrastructure/`. Retry/backoff exists only twice, with
different jobs (`infrastructure/llm/call_errors.call_with_backoff` for LLM calls and
`infrastructure/seo_providers/http_cache.HttpTransport._wait` for provider HTTP), and nobody else re-implements it.
All provider HTTP goes through `HttpTransport`. Inside this slice, httpx is imported only in `http_cache.py` and
`dataforseo.py` (for `BasicAuth`). The only other HTTP code in `src/` is outside this slice
(`onpage/content_studio/competitor_fetcher.py` and `repo_analysis/measurement/*`), and the dependency rules already
document it. Every broad `except Exception` in the slice has a stated "degrade, never fatal / never a silent no"
reason, and the error is recorded or logged. Only 6 functions are 45 lines or longer. The real problems are a few
copy-pasted blocks, similar-looking helpers that are not actually the same, and some dead re-exports.

Each finding lists: ID · location · problem · proposed change · why · risk · recommendation.

---

### APPROVE (safe, behavior-preserving, covered by the existing tests)

#### K1 · infrastructure/seo_providers/google_ads.py:`GoogleAdsClient._token` (93-103) + search_console.py:`SearchConsoleClient._token` (56-66)
- **Problem:** The Google OAuth refresh-token exchange is copied in both files. `TOKEN_URL`, the form body,
  `cacheable=False` and the access-token check are identical. Only the provider name in the error message differs.
- **Change:** Add one function next to the transport (in `http_cache.py`, or a 15-line `google_oauth.py` in
  `seo_providers/`): `refresh_access_token(transport, client_id, client_secret, refresh_token, provider) -> str`. It
  raises `ProviderError(provider + ': OAuth token refresh returned no access_token')`. Each `_token()` keeps its
  `_access_token` memo and calls this function.
- **Why:** This is the only real code duplication among the adapters. Two credential flows that can drift apart.
- **Risk:** low. `tests/test_keyword_providers.py` already fakes `oauth2.googleapis.com/token`.
- **APPROVE**

#### K2 · keyword_research/evidence/research_toolkit.py:`normalize` (31-32)
- **Problem:** This is a second copy of `keyword_text.normalize`. `' '.join(s.lower().split())` and
  `re.sub(r'\s+',' ',s).strip().lower()` give the same result for any `str`: `\s` and `str.split()` both use
  `str.isspace`. The module that "defines a keyword's identity" therefore has two copies.
- **Change:** Delete the local function and use `from seo_agents.keyword_research.keyword_text import normalize`.
- **Why:** One identity function for keywords across the stage, as the `keyword_text` docstring already claims.
- **Risk:** low. The only difference is non-`str` input: an int keyword from a provider would now become `'123'`
  instead of raising `AttributeError`.
- **APPROVE**

#### K3 · keyword_research/evidence/research_toolkit.py:`expand` (279-294), `competitor_keywords` (342-355), `_enrich_dataforseo` (149)
- **Problem:** The way to read a DataForSEO labs item is spelled out three times:
  `intent_of((item.get('search_intent_info') or {}).get('main_intent'))`, and twice the rationale fragment
  `'(volume ' + str(info.get('search_volume')) + ', kd ' + str((item.get('keyword_properties') or {}).get('keyword_difficulty')) + ')'`.
- **Change:** Add two module helpers, `labs_intent(item)` and `volume_kd_note(item)`, that return exactly the same
  strings, and use them in all three places.
- **Why:** Knowledge of the DataForSEO response shape ends up in one place inside the toolkit. Rationale strings go
  to the CSV, so the format must stay byte-identical, and these helpers guarantee that.
- **Risk:** low.
- **APPROVE**

#### K4 · keyword_research/evidence/research_toolkit.py:`ProviderResearchToolkit.enrich` (104-135)
- **Problem:** `enrich` calls three `_enrich_<provider>` helpers. The fourth source (per-keyword SERP: the call,
  error handling, two computed metrics and a 4-condition competitor-URL filter) sits inline inside the loop, so
  the loop body mixes I/O, error recording and URL filtering.
- **Change:** Move lines 117-131 into `_enrich_serp(self, key, ev, market, page, evidence)`, in the same order.
  The loop becomes `_computed_trend` → `_enrich_serp` (when `dataforseo and enrich_serp`) → `content_alignment`.
- **Why:** Same structure as the other providers; `enrich` reads as a list of steps.
- **Risk:** low. The order of metric writes and the `_fail` calls stay the same.
- **APPROVE**

#### K5 · keyword_research/keyword_research.py: repeated provider try/except (291, 313, 328, 473, 479, 487, 495)
- **Problem:** Seven copies of
  `try: ... except Exception as error: errors.append(f'{label}: {type(error).__name__}: {str(error)[:200]}')`.
  A helper for this already exists (`ExpandNode.call`, 287-293), but only `ExpandNode` uses it. The error strings
  end up in `pages/<id>.json` and `summary.json`, so their format is part of the output.
- **Change:** Promote `ExpandNode.call` to a module function `attempt(fn, label, errors, default=())` that returns
  `fn()` or the default. Use it in `EnrichNode` (enrich and compare_trends), `CompetitorDiscoveryNode.discover`
  (competitor_urls, competitor_keywords with label `f'competitor_keywords {url}'`, page_queries, the
  `'enrich competitor keywords'` call) and `ExpandNode`. Keep the explicit try/except where the handler does more
  than record the error: `GenerateNode` (log), `JudgeNode` (sets `why`), `BusinessProfileNode` (fallback profile),
  `LoadNode` (different message format, no truncation), `ResearchLoopNode` (traceback).
- **Why:** About 35 lines shorter. The "provider failure is recorded, never fatal" rule lives in one place and the
  error format can no longer drift between nodes.
- **Risk:** low-med. Keep labels and the 200-char cut exactly as they are. For the compare_trends loop,
  `continue` becomes "skip merge when the result is the default". Pin this with a test that injects a raising
  toolkit and compares `errors` before and after the change.
- **APPROVE**

#### K6 · sandbox/runners/local_runner.py:`LocalResult` (12-20) + runners/docker_sandbox.py:`DockerResult` (24-32)
- **Problem:** Two identical classes (stdout/stderr/exit_code + `success`).
- **Change:** Keep a single `CommandResult` in `local_runner.py`. Set `LocalResult = CommandResult`, and in
  `docker_sandbox.py` set `DockerResult = CommandResult` (imported from `local_runner`). Tests import both names, so
  keep both aliases.
- **Why:** Duplicate type. The runner protocol (`run().success/stdout/stderr`) gets one definition.
- **Risk:** low.
- **APPROVE**

#### K7 · sandbox/runners/docker_sandbox.py:`docker_stdout` (127-129)
- **Problem:** The name says it returns stdout, but it returns the whole `CompletedProcess`. The callers read
  `.stdout`, `.returncode` and `.stderr`.
- **Change:** Rename it to `run_docker(args)`. There are 4 call sites, all in this file, and no test references.
- **Why:** The name says the wrong thing.
- **Risk:** low.
- **APPROVE**

#### K8 · sandbox/git/pull_request.py:`create_pr` (162-242, 81 lines)
- **Problem:** One function validates the inputs, serializes the reports, scrubs paths, picks the branch, title and
  body (pure logic), and then runs about 12 git/gh subprocess steps. The pure half can only be tested through a fake
  runner.
- **Change:** Move lines 167-187 into a pure function `prepare_pr(github_url, reports, extra_files, *, base_sha,
  summary, branch, excluded) -> dict(owner, repo, target, files, branch, title, body)`. It does the same validation
  in the same order (the comment "Serialize every payload before any GitHub or filesystem mutation" stays true).
  `create_pr` calls it and keeps the git/gh sequence exactly as it is.
- **Why:** Separates the decision logic from external I/O. The PR body and branch rules become unit-testable without
  mocking git.
- **Risk:** low. `tests/test_sandbox_security.py` already drives `create_pr` through a fake runner.
- **APPROVE**

#### K9 · keyword_research/contracts.py:`ResearchToolkit.serp` (279), `KeywordGenerator.generate` (290-292)
- **Problem:** The Protocols describe less than the code actually uses. The workflow passes `competitor_evidence=`
  and `site_pages=` to `generate` (through `KeywordResearchWorkflow.generator_extras`, which uses `inspect`), and the
  toolkit's `serp()` takes `raise_errors=`. The dependency-rules doc tells readers to inject "any object with those
  methods". Someone reading only the Protocol cannot tell where the `inspect` workaround in
  `keyword_research.py:635-643` comes from.
- **Change:** Documentation/typing only. Add `competitor_evidence: dict | None = None, site_pages: list | None = None`
  to `KeywordGenerator.generate` and `raise_errors: bool = False` to `ResearchToolkit.serp`, plus a one-line note that
  the two `generate` kwargs are optional for injected generators (that is why `generator_extras` filters them).
  `generator_extras` itself stays, because removing it would break injected generators with the narrow signature
  (the test fake at `tests/test_keyword_workflow.py:78`).
- **Why:** The interface then matches the code.
- **Risk:** low (no runtime effect).
- **APPROVE**

#### K10 · keyword_research/page_selection.py:12
- **Problem:** `from ...exploration_reports import ExplorationReportsLoader, select_page_ids, selectable  # noqa: F401`.
  `selectable` is never used, either here or through `page_selection.selectable` (checked with grep across src/tests).
  The module is also imported as `m` (line 11) only to call `m.clean`, which is a cryptic alias.
- **Change:** Drop `selectable` and the `noqa`. Replace `as m` with `from ...exploration_reports import clean` and
  call `clean(item)`.
- **Why:** A dead re-export and a confusing name.
- **Risk:** low.
- **APPROVE**

#### K11 · keyword_research/evidence/metrics_compute.py:`seasonal_peak_months` (145-146)
- **Problem:** Dead code: no callers in src/ or tests/ (`mc.seasonal_peak_months` matches nothing; the many hits for
  `seasonal_peak_months` are the metric key). `trend_direction` (141) is used only by tests, which is fine to keep.
- **Change:** Delete `seasonal_peak_months()`. Leave the module docstring line, which describes the metric.
- **Risk:** low.
- **APPROVE**

#### K12 · keyword_research/evidence/research_toolkit.py:`compare_trends` (378-379)
- **Problem:** The Google Trends batch size of 5 is written four times: literal `5` here (twice),
  `trends.BATCH`, `dataforseo.BATCH_LIMITS[EP_TRENDS]` and `keyword_research.TREND_GROUP`. The workflow already sends
  groups of 5, so in production this loop runs once per call.
- **Change:** Import `BATCH` from `seo_providers.trends` and use it here. Keep `TREND_GROUP = 5` in the workflow but
  set it as `TREND_GROUP = BATCH`. That import is allowed: keyword_research → infrastructure.
- **Why:** One constant for an external API limit.
- **Risk:** low.
- **APPROVE**

#### K13 · infrastructure/llm/skill_writer.py:`system_message` (38-44)
- **Problem:** A broad `except Exception` wraps the import of an internal sibling module (`prompt_caching`) and a
  pure function that cannot fail. The comment "caching helper is optional" is out of date: the helper is part of the
  same package.
- **Change:** `return cached_system_message(system, model)`, with the import at module top. Drop the
  `SystemMessage` fallback.
- **Why:** Swallowing broad exceptions for no reason hides real bugs.
- **Risk:** low. `cached_system_message` only calls `getattr`/`str.startswith` and the `SystemMessage` constructor,
  which the fallback would call anyway.
- **APPROVE**

---

### DEFER / REJECT

#### K14 · env readers: config/env_settings.py:`env_flag` (6), seo_providers/http_cache.py:`env_flag` (33) / `env_number` (40), orchestrator.py:`env_flag` (201), keyword_research.py:`env_int` (79), sandbox/host_pipeline.py:`render_runtime_requested` (68)
- **Problem:** Three functions are called `env_flag`, and each treats truthiness differently:
  - config: anything except `0/''/false/False` is true;
  - http_cache: blank means the default, and `0/false/no/off` (case-insensitive) is false;
  - orchestrator: only `1/true/yes` is true.

  `env_int` raises on invalid input, while `env_number` logs and falls back. On top of that, about 20 modules call
  `int(os.getenv(X, 'n'))` directly (most are outside this slice). That is why `keyword_research/__main__.py:38-40`
  deletes empty `OPENROUTER_*`/`SEO_KEYWORD_*` variables.
- **Why not now:** Unifying them changes which values count as true and how invalid input is handled. That is a
  behavior change. Moving `env_number` into `config/` would also break the rule that `config` imports only the
  standard library (it logs via `runtime`).
- **Smallest acceptable step:** add a docstring to each `env_flag` that states its truthiness rule, or rename
  `http_cache.env_flag` to `env_enabled` (only 3 internal call sites).
- **DEFER**

#### K15 · keyword_research/keyword_research.py (733 lines): split into modules
- **Problem:** It is the biggest file in the slice. Nodes, helpers, state and the workflow all live in one file.
- **Why not now:** The file reads top to bottom in the same order as its docstring diagram. Every node is 10-40
  lines, and no function is over 45 lines. Splitting it into nodes/helpers/settings modules adds jumping between
  files without reducing complexity. K5 already removes the main noise.
- **DEFER**

#### K16 · Similar names with different algorithms: `domain_of` (keyword_text:46 vs metrics_compute:76), `page_type_guess` (page_selection:17 vs metrics_compute:174), `stem`/`tokens` (keyword_text, metrics_compute, gates.`_stem`/`keyword_key`), `normalize_keyword` (candidate_validation:92), competitor terms (gates.`_competitor_terms`:70 vs candidate_validation.`competitor_terms`:153)
- **Problem:** These look like duplicates, but each one behaves differently:
  - `domain_of`: `None` vs `''` for empty input; port and userinfo handling;
  - `page_type_guess`: own-page vs SERP-result vocabularies;
  - `stem`: plural-only vs suffix stripping;
  - `normalize_keyword`: NFKC plus stripping punctuation at the edges;
  - competitor terms: the `www\d?` rule and the substring-of-own-brand rule differ.
- **Why:** Merging any of them changes gate, validator or score outputs. **REJECT merging.** Optional cosmetic step:
  rename `metrics_compute.page_type_guess` to `serp_page_type` and add a one-line "differs from X because Y" note to
  each docstring. DEFER that step.
- **REJECT (merge) / DEFER (rename)**

#### K17 · judge/decision.py:`decide` (115-207, 93 lines)
- **Problem:** Over the size threshold.
- **Why not now:** It is the decision table from the module docstring, implemented row by row with `# R1..V5`
  markers. Splitting it would separate the code from the audit table the docstring promises. The same reasoning
  covers `gates.run_gates` (58 lines, one gate per block) and `candidate_validation.candidate_error` (60 lines, one
  rule per line).
- **REJECT**

#### K18 · judge/decision.py:`_n`/`_choice`/`_score` (82-94) vs judge/scoring.py:`_noul`/`_score` (51-60)
- **Problem:** `_n` and `_noul` are identical. `_score` has the same name in both files but returns different
  things (raw vs `/3`).
- **Change:** Optionally move `noul_of(answers, qid)` into `jev_questions.py` next to `noul_band`.
- **Why defer:** The gain is three lines. The same-named `_score` is the bigger confusion: if done, rename the scoring
  one to `_score_fraction`.
- **DEFER**

#### K19 · stdlib `logging` in judge/keyword_judge.py:22 and typesafe/jev_client.py:26 vs `runtime.step_logger.log` everywhere else
- **Problem:** Two logging channels. Warnings from the Jev path go to stderr through logging's last-resort handler,
  while everything else prints timestamped lines to stdout.
- **Why defer:** Switching changes the output stream and format, which the sandbox streams back to the host. That is
  an observable behavior change, so it should be a deliberate decision.
- **DEFER**

#### K20 · Wrapper classes around functions: `SandboxPipeline`, `RepositoryCloner`, `PullRequestPublisher`, `GitHubUrlValidator`, `ContainerEntrypoint`
- **Problem:** Each class only delegates to a module function. `ContainerEntrypoint` (container_entrypoint.py:67) has
  no callers; it is mentioned only in the main.py docstring.
- **Why not now:** The classes are part of the documented `__all__` and tool-registry API, and main.py and
  orchestrator.py use the class form. Deleting `ContainerEntrypoint` is safe in code but touches docs.
- **DEFER.** Remove `ContainerEntrypoint` only together with a docs pass.

#### K21 · sandbox/host_pipeline.py:38 `PIP_DEPS = project_dependencies()` reads pyproject.toml at import time
- **Problem:** Importing `seo_agents.sandbox` (even just for `report_bundle`) does file I/O and fails if
  pyproject.toml is missing, for example when the package is installed as a wheel.
- **Why defer:** `tests/test_sandbox_runtime.py` imports `PIP_DEPS` as a constant. Making it lazy changes the module
  API.
- **DEFER**

#### K22 · infrastructure/seo_providers/http_cache.py:`utc_now` (176)
- **Problem:** A time helper lives in the HTTP module and is used by `research_toolkit` and `trends`. Its format
  (`...Z`) differs from `keyword_research.now()` (`+00:00`) and from the output writer's fallback.
- **Why not now:** The strings are written into provenance and output JSON, so they cannot be unified. Moving the
  helper alone is cosmetic.
- **REJECT**

#### K23 · Unifying `HttpTransport` retries with `call_with_backoff`
- **Why reject:** They classify errors differently (HTTP status + Retry-After vs LLM auth/transport text
  heuristics), and the Jev SDK has its own `RetryPolicy`. These are legitimately different jobs.
- **REJECT**

#### K24 · orchestrator.py, main.py
- **Finding:** `orchestrator.env_flag` duplicates the semantics of `host_pipeline.render_runtime_requested`. Its
  self-containment is intentional, so keep the file flat and leave it as is. In `main.py`, an invalid URL returns
  exit code 2 but a missing token raises `RuntimeError`. That inconsistency is behavior; leave it.
- **No change.**

---

### Adapter separation (requested check)

- `keyword_research/evidence/research_toolkit.py` is the only keyword module that imports `seo_providers`. It turns
  raw provider dicts into `Metric`/`Provenance`/`KeywordCandidate` objects. Knowledge of the DataForSEO response
  shape (`keyword_info`, `keyword_properties`, `search_intent_info`, SERP `items`) leaks into it through `parse_serp`
  and the `_enrich_*` methods. It cannot move into `dataforseo.py`, because infrastructure must not import keyword
  contracts. K3 is the right-sized fix: it collects that knowledge in a few helpers.
- `metrics_compute.py` is pure (no I/O), and `onpage/content_studio` also uses it. It is correctly placed.
- `judge/keyword_judge.py` depends only on the `JevBackend` Protocol and `JevClient.from_env`. The Jev
  question/threshold logic stays in the feature (`jev_questions.py`). This separation is clean.
- `generation/llm_writer.py` subclasses `infrastructure/llm/skill_writer.SkillWriter`. Prompts and limits stay in
  the feature, and the loop stays in infrastructure. Clean, apart from the naming nit: `skill_writer` imports
  `onpage_writer_retry_feedback` (`config/prompts/system_prompts.py:75`) for the keyword writer too. A rename to
  `skill_writer_retry_feedback` with an alias would make that clearer (cosmetic, DEFER).

### scripts/ and pyproject.toml
- `pyproject.toml` has a single entry point, `seo-agents = "seo_agents.main:main"`, which is correct. The second CLI
  (`python -m seo_agents.keyword_research`) is not registered. That is fine, and it is documented in its own
  docstring.
- `scripts/benchmark_exploration.py` and `scripts/score_fixtures.py` are offline repo_analysis tools. They import
  nothing from this slice, so there is nothing to change.

---

### Modules reviewed (68)

| File | Verdict |
| --- | --- |
| `__init__.py` | Fine. `load_dotenv()` at import is the documented credential path. |
| `main.py` | Fine. Host CLI: allowlisted env forwarding, docker sandbox, PR URL. |
| `orchestrator.py` | Fine. Keep flat and unchanged (K24). |
| `config/__init__.py` | Fine. Docstring only. |
| `config/env_settings.py` | Fine. One of three `env_flag`s with different semantics (K14). |
| `config/framework_head_recipes.py` | Fine. Shared head-recipe table plus `HeadRecipeTool`; logic-in-config is documented in the ADR. |
| `config/models.py` | Fine. Clear tier/agent model table. |
| `config/prompts/__init__.py` | Fine. Path constants. |
| `config/prompts/prompt_files.py` | Fine. |
| `config/prompts/system_prompts.py` | Fine. `onpage_writer_retry_feedback` is also used by the keyword writer (naming nit). |
| `config/signal_profiles/__init__.py` | Fine. |
| `config/tool_mapping.py` | Fine. Registry, guarded by a test. |
| `infrastructure/__init__.py` | Fine. |
| `infrastructure/llm/__init__.py` | Fine. Re-exports are used by tests (`llm.reset_usage`, `usage_scope`, ...). |
| `infrastructure/llm/call_errors.py` | Fine. The single LLM backoff. |
| `infrastructure/llm/chat_model_factory.py` | Fine. |
| `infrastructure/llm/json_parsing.py` | Fine. |
| `infrastructure/llm/model_tiers.py` | Fine. |
| `infrastructure/llm/prompt_caching.py` | Fine. Its broad except in `with_json_schema` is justified. |
| `infrastructure/llm/skill_writer.py` | Good. Pointless broad except in `system_message` (K13). |
| `infrastructure/llm/usage_tracking.py` | Fine. Process-global tally with a lock. |
| `infrastructure/seo_providers/__init__.py` | Fine. |
| `infrastructure/seo_providers/dataforseo.py` | Fine. Clean adapter with a spend guard. |
| `infrastructure/seo_providers/google_ads.py` | OAuth refresh duplicated (K1). |
| `infrastructure/seo_providers/http_cache.py` | Good. Single transport/cache/retry. Its `env_flag` and `utc_now` are odd residents here (K14, K22). |
| `infrastructure/seo_providers/questions.py` | Fine. |
| `infrastructure/seo_providers/search_console.py` | OAuth refresh duplicated (K1). |
| `infrastructure/seo_providers/trends.py` | Fine. `BATCH` should be the single constant (K12). |
| `infrastructure/typesafe/__init__.py` | Fine. |
| `infrastructure/typesafe/jev_client.py` | Fine. Error-never-"no" contract is clear. Uses stdlib logging (K19). |
| `keyword_research/__init__.py` | Fine. Lazy public API. |
| `keyword_research/__main__.py` | Fine. The empty-env deletion is a symptom of K14. |
| `keyword_research/contracts.py` | Good. Protocols lag the real signatures (K9). |
| `keyword_research/keyword_research.py` | Good overall. Repeated try/except blocks (K5); keep as one file (K15). |
| `keyword_research/keyword_text.py` | Fine. The canonical `normalize` (K2). |
| `keyword_research/page_selection.py` | Dead `selectable` re-export and a cryptic `m` alias (K10). |
| `keyword_research/evidence/__init__.py` | Fine. |
| `keyword_research/evidence/metrics_compute.py` | Fine, pure. Dead `seasonal_peak_months` (K11); name overlaps (K16). |
| `keyword_research/evidence/research_toolkit.py` | Duplicate `normalize` (K2), copied DataForSEO parsing (K3), inline SERP block (K4), literal 5 (K12). |
| `keyword_research/generation/__init__.py` | Fine. |
| `keyword_research/generation/business_profiler.py` | Fine. |
| `keyword_research/generation/candidate_validation.py` | Fine. Long rule list on purpose (K17). |
| `keyword_research/generation/keyword_generator.py` | Fine. Thread-local `last_meta` is justified. |
| `keyword_research/generation/llm_writer.py` | Fine. Thin `SkillWriter` subclass. |
| `keyword_research/judge/__init__.py` | Fine. |
| `keyword_research/judge/decision.py` | Fine. The decision table maps 1:1 to the docstring (K17); small helper overlap (K18). |
| `keyword_research/judge/gates.py` | Fine. Its own competitor-term rule (K16). |
| `keyword_research/judge/jev_questions.py` | Fine. A good "audit here" module. |
| `keyword_research/judge/keyword_judge.py` | Fine. Clean seam to `JevBackend`. Uses stdlib logging (K19). |
| `keyword_research/judge/scoring.py` | Fine. `_score` name clash with decision.py (K18). |
| `keyword_research/mapping/__init__.py` | Fine. |
| `keyword_research/mapping/keyword_mapper.py` | Fine. Clear passes; broad except is justified. |
| `keyword_research/output/__init__.py` | Fine. |
| `keyword_research/output/keyword_output_writer.py` | Fine. Output format must not change. |
| `runtime/__init__.py` | Fine. |
| `runtime/state_reducers.py` | Fine. All three reducers are used. |
| `runtime/step_logger.py` | Fine. |
| `sandbox/__init__.py` | Fine. Public `__all__`. |
| `sandbox/container_entrypoint.py` | Fine. Unused `ContainerEntrypoint` class (K20); the re-export is used by a test. |
| `sandbox/github_url_validation.py` | Fine. The class wrapper is redundant but public (K20). |
| `sandbox/host_pipeline.py` | Fine. Reads pyproject at import time (K21). |
| `sandbox/report_bundle.py` | Fine. |
| `sandbox/git/__init__.py` | Fine. |
| `sandbox/git/pull_request.py` | `create_pr` mixes logic and git/gh I/O (K8). |
| `sandbox/git/repository_clone.py` | Fine. |
| `sandbox/runners/__init__.py` | Fine. |
| `sandbox/runners/docker_sandbox.py` | Duplicate result class (K6) and the misnamed `docker_stdout` (K7). |
| `sandbox/runners/local_runner.py` | Duplicate result class (K6). |
