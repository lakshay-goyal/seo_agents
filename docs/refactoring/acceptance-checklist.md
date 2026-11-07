# Acceptance checklist

> Historical document: written before the pipeline-aligned layout of [ADR 0004](../decisions/0004-pipeline-aligned-layout.md). Old paths map to new ones in [learning-layout-rename-map.md](learning-layout-rename-map.md).

Built from the approved findings in [repository-audit.md](repository-audit.md); tasks in
[refactoring-plan.md](refactoring-plan.md). A box is ticked only with recorded evidence. Status: **COMPLETE** (plus B1-B3 bug fixes, see follow-up section)
(2026-11-06). Pre-refactor reference: a tarball of `src/ tests/ docs/ scripts/` taken before any change (the branch
already carried uncommitted work, so `git diff` is not a usable baseline).

## Global gates

| Gate | How verified | Result |
| --- | --- | --- |
| G1 Test suite green | `uv run pytest -q -p no:cacheprovider` | [x] 785 passed (781 before + 4 new: the K5 error-string pin, and one `test_every_module_imports` case for each of the 3 new modules) |
| G2 Behaviour unchanged | snapshot script (kept outside the repo, session scratchpad `snapshot.py`): `repo_analysis` (site model on, no render/build) + `onpage` (offline: model calls fail closed, offline competitor research) on all 19 fixture sites in `tests/fixtures/sites/`; JSON normalised for timestamps, timings, local port, `sha256` of port-bearing files; `diff -r` vs baseline | [x] 1,056 files, diff empty (final run after remediation). Baseline proven deterministic by two identical runs |
| G3 Import directions hold | `tests/test_import_boundaries.py` | [x] pass (lazy-import probe repointed to a still-existing lazy import, see I1) |
| G4 Registry resolves | `tests/test_tool_mapping.py` | [x] pass; no `module:Class` entry needed changing |
| G5 Site model no longer loads the deprecated legacy package | `python -X importtime -c "import seo_agents.repo_analysis.<m>"` for `site_model.site_model_builder`, `site_model.site_model_workflow`, `measurement.page_renderer`, `tools.http.runtime_observation` | [x] 0 `legacy_llm_extractors` modules for each (before: loaded, with `langchain_core.tools`) |
| G6 Orchestrator / host CLI untouched | `diff` of `orchestrator.py`, `main.py` vs pre-refactor copy | [x] identical |
| G7 Independent structural review | R1 reviewer (read-only, fresh context) diffed all 75 changed/new files vs the pre copy | [x] 0 behaviour bugs; 4 structural + 8 cosmetic findings, resolved below (I4) |
| G8 No new lint errors | `uvx ruff check --select F src` | [x] 1 error (unused `Decision` import in `keyword_judge.py`), identical in the pre-refactor copy, so none introduced |

## Per-finding evidence

Evidence key: **grep** = definition/usage count after the change; **snap** = G2 diff empty; **tests** = named test
files green.

### W1: repo_analysis agents / tools / evidence

| ID | Done | Evidence |
| --- | --- | --- |
| A1 | [x] | grep: `_paths_for`, `schema_types_of`, `build_legacy_extraction_graph`, `extract_category`, `_descendant_literal` have 0 defs / 0 refs; repo_analysis `GENERIC_ANCHORS` gone (remaining one is the live onpage copy) |
| A2 | [x] | grep: `get_adapter`, `build_plan`, `layout_files`, `metadata_declarations`, `.adapter(` 0 refs; `FrameworkRouteAdapters.routes` intact; tests |
| A3 | [x] | grep: `replace('~', '~0')` appears once (`source_index.pointer_escape`); `escape_pointer` 0 refs; snap |
| A4 | [x] | inline resolver loops replaced by `resolve_pointer`; same exceptions caught; `test_exploration_agents`, `test_agent_handoff` |
| A5 | [x] | one `FRONT_MATTER` with this pattern (`page_inventory`); `element_index` keeps its back-reference variant (different regex, by design) |
| A6 | [x] | `tree_sitter_parser`; `_ts_parser` and the `_parser` alias deleted after I1 |
| A7 | [x] | `fetch_baseline` lives in `tools/http/http_probe.py`; consumers import it from there (I1); G5 |
| A8 | [x] | new `tools/repository/hosting_rules.py`, `tools/content/robots_sitemap.py`; grep: no module under `agents/` imports a different agent package's module |
| A9 | [x] | `analyze_page_inventory` ~35 lines over 6 helpers; quadratic `sum(...)` replaced by per-file counter; evidence call order kept; snap |
| A10 | [x] | `_convention_routes`, `_declared_routes`, `_apply_next_config`; snap; `test_skill_profiles` |
| A11 | [x] | `_resolve_refs`, `_link_components`; snap; `test_element_index_ir` |
| A12 | [x] | six `_validate_*` + `VALIDATORS`; raise-message set diffed byte-identical vs pre; `test_gap_workers_v2` |
| A13 | [x] | `_excluded_dir_reason`, `_summarise`; `capture()` untouched; `test_runtime_hardening`, `test_corpus_evidence` |
| B10 | [x] | legacy import moved inside `evidence_bundle.query_evidence`; G5 |

### W2: repo_analysis site model / measurement / output

| ID | Done | Evidence |
| --- | --- | --- |
| B1 | [x] | dead `try/except` deleted; known-bug comment; snap |
| B2 | [x] | `Builder.recipe` returns the `RECIPES` value; known-bug comment; snap |
| B4 | [x] | grep: `same_origin`, `render_enabled`, `CODE_EXCERPT_LINES`, `EXTRACTOR_VERSION`, `VERIFY_STATES`, `HEADING_TEXT_PROPS`, `_shift`, `INSTALL` 0 refs; `HOSTING_FILES[:10]` slice removed with the 2 never-read entries; snap |
| B5 | [x] | new `measurement/served_probes.py`; `site_model_builder.py` has 0 `urllib.request`/`build_opener`/`gzip`; consumers import from `served_probes` (re-export block removed in I4); `test_output_exploration` |
| B6 | [x] | `apply_gap_resolutions`, `attach_measurements`, `crawl_errors`; snap |
| B7 | [x] | `SOFT_404_RECIPE` + 7 family helpers; W2 equivalence script over 3,000 random models identical; snap |
| B8 | [x] | 5 `_attribute_*` methods, same order; equivalence over 1,500 random cases identical; `test_attribution_links`; snap |
| B9 | [x] | `start_preview(...)`; `prebuilt_allowed` -> `prebuilt_mode` (0 refs to old name) |
| B11 | [x] | one `CHROME = {'header','nav','footer','aside'}` (`html_summary`); `CMS_STACKS` alias removed (I4), `CMS_FAMILIES` used |
| B12 | [x] | `Context.entry_components` set in `__init__`; duplicate `shells` assignment gone; snap |
| B13 | [x] | stale module names fixed in 6 docstrings; output string `'lens agreement (attribution.py)'` untouched |

### W3: onpage / site_reports

| ID | Done | Evidence |
| --- | --- | --- |
| C1 | [x] | `platform_change` defined once (`check_helpers`), `headers_where`/`HEADERS_WHERE` once (`site_reports/head_recipes`); lazy shims in `indexability_check`: 0 |
| C2 | [x] | `CheckNode` gates on `self.check.depends_on`; `DEPENDS` 0 refs; docs updated |
| C3 | [x] | grep: `ContentPolicy`, `OnpageHeadRecipes`, `served_as_spa_html`, `clean_keyword`, `FAQ_HEADING`, `OPS/STATUSES/SCOPES` gone; `selectable` noqa re-import gone; `contains_query` wrapper gone |
| C4 | [x] | one def each: `human_date` (`article_renderer`), `shingles` (`content_validators`, re-exported by `article_rules`), `bare_host` (`check_helpers`), `LOGOISH` (`brand_and_site_type_detection`) |
| C5 | [x] | `outcome` calls `change_state` |
| C6 | [x] | one `strings_in(obj, skip)`; each caller passes its own skip set |
| C7 | [x] | `page_headers(ctx)` once, used by security + performance |
| C8 | [x] | `owns_site_items(ctx)` used by 4 checks; docstring explains `crawlability_check.emits_site_items` difference |
| C9 | [x] | `is_broken`, `broken_link_change`; call sites (and change order) unchanged |
| C10 | [x] | 7 module validators; AST check: string literals identical, no free variables; `test_onpage*` |
| C11 | [x] | `entity_node`, `article_node`, `product_node`, `type_list`, `generated_types`, `unique_inputs`; `test_structured_data`; snap |
| C12 | [x] | `title_findings`, `description_findings`, `meta_tag_findings`; snap |
| C13 | [x] | `mark_duplicate_conflicts` (documented mutation), `merge_platform_changes`, `topic_clusters`, `site_file_changes`; returned key order identical; snap |
| C14 | [x] | pure `page_record`, `page_row`; snap |
| C15 | [x] | 7 `ArticleValidator` steps; raise order + messages AST-checked identical; `test_onpage_content` |
| C16 | [x] | `add_target` imports `is_shell_file` directly |

### W4: keyword_research / infrastructure / sandbox

| ID | Done | Evidence |
| --- | --- | --- |
| K1 | [x] | `refresh_access_token` + `GOOGLE_TOKEN_URL` once in `http_cache`; `test_keyword_providers` |
| K2 | [x] | `research_toolkit` imports `keyword_text.normalize`; identical output checked over every Unicode code point |
| K3 | [x] | `labs_intent`, `volume_kd_note` used in 3 places; strings byte-identical |
| K4 | [x] | `_enrich_serp`; metric write order unchanged |
| K5 | [x] | `attempt()` called at 8 sites (review 2 corrected the earlier "9x", which counted the definition); `except Exception` in `keyword_research.py` 13 -> 7 (the rest do more than record); new `ProviderErrorTests` pins all 7 labels, the 200-char cut and order, passed before and after |
| K6 | [x] | one `CommandResult`; `LocalResult`/`DockerResult` aliases (imported by tests) |
| K7 | [x] | `docker_stdout` 0 refs; `run_docker` |
| K8 | [x] | `prepare_pr` (validation + content), `create_pr` git/gh sequence unchanged; `test_sandbox_security` |
| K9 | [x] | Protocols list `raise_errors`, `competitor_evidence`, `site_pages` |
| K10 | [x] | `page_selection` imports `clean`; dead `selectable` re-export gone |
| K11 | [x] | `seasonal_peak_months()` function 0 defs (remaining hits are the metric key, as intended) |
| K12 | [x] | toolkit uses `trends.BATCH`; workflow keeps its own `TREND_GROUP = 5` (I4: avoids the stage importing a concrete provider) |
| K13 | [x] | `system_message` has no broad except; full suite (G1) |

### Main: integration, docs, remediation

| ID | Done | Evidence |
| --- | --- | --- |
| I1 | [x] | `source_lens` -> `tree_sitter_parser`; `served_probes`/`page_renderer` -> `http_probe.fetch_baseline`; `_parser` alias deleted; lazy-import probe in `test_import_boundaries.py` repointed (the old probe targeted the dead B2 import); `test_skill_docs.py` map lists the new tool modules |
| I2 | [x] | `docs/architecture/overview.md` (no `DEPENDS`), `dependency-rules.md` (git in `onpage/output/pr_publisher.py`, served probes, agent/tool and check import directions), `repo_analysis/README.md` tree (3 new modules) |
| I3 | [x] | G1-G8 |
| I4 | [x] | R1 findings: F1 unused re-exports removed (consumers import `served_probes`); F2 README; F3 `resolve_pointer` moved to `source_index` (legacy retrieval tools no longer load `observation_verification`/`tree_sitter` at import); F4 workflow constant restored; F5 blank lines; F6 unused parameter; F7 docstring; F9 lazy imports made module-level; F10 alias removed; F12 kept parameters documented in the known-bug comments. Not changed: F8 (three reads of the same QA lists; harmless), F11 (wide signatures are faithful cuts prescribed by the audit) |
| W4 side effect | [x] | the new K5 test first wrote into `tests/fixtures/onpage/vite-spa/seo_reports/keywords/`; fixed to use a temp dir, stray folder removed; `git status tests/fixtures` clean |

## Follow-up: bug fixes B1-B3 (output changes, approved by the user)

| ID | Fix | Evidence |
| --- | --- | --- |
| B1 | Kept the local per-page rule as the single source and removed the unused `pages` parameter: `head_scope_for(page, fingerprint)`. Calling `config.framework_head_recipes.head_scope` instead would make output worse: it decides from the framework alone and can return `'mixed'`, which the routes schema rejects. Docstring records why. | new `test_head_scope_for_uses_the_page_title_edit`; snapshot: no change (this path's output was already the local rule) |
| B2 | `Builder.recipe()`: curated `RECIPES` line first; for frameworks missing from it, the shared framework recipe's `mechanism` (still a string, schema unchanged); generic line only for unknown stacks | new `test_recipe_prefers_curated_line_then_shared_framework_recipe`; snapshot: only `express/exploration/metadata.json` (3 routes now get the server-template recipe) and its manifest size/token entry change; on-page output unchanged |
| B3 | `expand_suggested_instances` now sends one `{url, route, template, source}` per suggested URL and reads the `added` rows of `merge_suggested_instances`'s `(pages, added)` result; dead `ImportError/TypeError` fallback removed | new `test_gap_suggested_instances_become_pages` (2 pages added, known URL and placeholder skipped, page budget respected); the pre-fix code returns 0 for the same input. Snapshot cannot show it (gap workers need a model offline). Note: `merge_suggested_instances` appends `'gap-suggested'` to `discovered_by` of already-known manifest rows, as its docstring states |
| Gate | `uv run pytest -q`: 788 passed | |

## Not done (by decision, see audit)

- All DEFER/REJECT items in the audit (look-alike helpers with different semantics, legacy extractor internals,
  `env_flag` variants, splitting `keyword_research.py`, narrowing fallback excepts, lazy `PIP_DEPS`).

## Review 2 (independent structural review, 2026-11-06)

Details and per-item evidence: [remediation-checklist.md](remediation-checklist.md).

| Gate | Result |
| --- | --- |
| Plan-task re-verification | all tasks confirmed; K5 (count), K12 (constant still tripled) and the B3 follow-up (undocumented `discovered_by` effect) were partial and are fixed / documented |
| New findings | 45 (P1 21, P2 8, P3 16 groups); all feasible ones done |
| G1 tests | 796 passed (8 new boundary rules) |
| G2 behaviour | 1,056 snapshot files, 0 differences except embedded offline-error traceback line numbers (41 files) |
| G3 imports | `test_import_boundaries.py` now also enforces sub-package directions inside `onpage` and `repo_analysis` |
| G5 legacy package | 0 `legacy_llm_extractors` modules on the site-model path |
| G6 orchestrator / main | identical |
| G8 lint | `ruff --select F src` clean (the pre-existing `Decision` import is gone) |
| Open | see remediation-checklist "Open items" (B3 aliasing choice, K20 needs a `main.py` docstring edit) |

