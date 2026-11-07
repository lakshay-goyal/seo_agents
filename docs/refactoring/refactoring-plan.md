# Refactoring plan

> Historical document: written before the pipeline-aligned layout of [ADR 0004](../decisions/0004-pipeline-aligned-layout.md). Old paths map to new ones in [learning-layout-rename-map.md](learning-layout-rename-map.md).

Source of tasks: [repository-audit.md](repository-audit.md) (approved items only). Rules: [architecture-spec.md](architecture-spec.md).
Evidence of completion: [acceptance-checklist.md](acceptance-checklist.md).

**Status (2026-11-06): all tasks below are done and verified** (785 tests, behaviour snapshot identical); see the checklist.
Review 2 re-verified them and fixed the remaining gaps: [remediation-checklist.md](remediation-checklist.md).

## Principles applied

- **Behaviour first.** Every task is a move, extraction, merge of byte-identical code, or deletion of dead code.
  Anything that would change output is out of scope (B3, real fixes of B1/B2, all DEFER items).
- **No new patterns** unless they remove real duplication. The plan adds no new classes, Protocols or registries.
  The one dispatch table added (A12 `VALIDATORS`) replaces a six-branch `if` chain with a named function per task.
- **Old names stay importable** where tests, the `config/tool_mapping.py` registry, or other packages import them
  (re-export at the old location).
- **Call order is preserved** where it is observable: evidence id suffixes (A9-A11), gap order (B8), issue append
  order before the stable sort (B7), first-raised validation message fed to the model repair loop (C10, C15, A12),
  provider error strings in output JSON (K5).

## Shared contracts (fixed before parallel work)

These are the new homes other tasks depend on. Each is created by the owning workstream; nobody else edits them.

| Contract | Home | Owner | Consumers |
| --- | --- | --- | --- |
| `pointer_escape(token)` (applies `str()`) | `repo_analysis/tools/repository/source_index.py` | W1 | element_index, source_context, repository_retrieval_tools, evidence_bundle |
| `tree_sitter_parser(language)` (+ `_parser` alias) | `repo_analysis/tools/parsing/element_index.py` | W1 | framework_route_adapters, `site_model/source_lens.py` (switched in I1) |
| `fetch_baseline` new home + re-export in `runtime_observation` | `repo_analysis/tools/http/http_probe.py` | W1 | site_model_builder, page_renderer (switched in I1) |
| `CHROME` | `repo_analysis/measurement/html_summary.py` | W2 | source_lens, exploration_writer |
| `served_probes` module (+ re-exports in `site_model_builder`) | `repo_analysis/measurement/served_probes.py` | W2 | site_model_workflow, tests |
| `platform_change`, `strings_in`, `page_headers`, `owns_site_items`, `bare_host` | `onpage/checks/check_helpers.py` | W3 | onpage checks |
| `HEADERS_WHERE`, `headers_where` | `site_reports/head_recipes.py` | W3 | security, performance, indexability checks |
| `shingles(text, n=8)` | `onpage/validation/content_validators.py` | W3 | page_plan_check, article_rules (re-export) |
| `CommandResult` (+ `LocalResult`/`DockerResult` aliases) | `sandbox/runners/local_runner.py` | W4 | docker_sandbox |
| `refresh_access_token(...)` | `infrastructure/seo_providers/http_cache.py` | W4 | google_ads, search_console |
| `attempt(fn, label, errors, default=())` | `keyword_research/keyword_research.py` | W4 | nodes in the same file |

## Workstreams and file ownership (no overlap)

| WS | Role (goal step 4) | Owns | Tasks |
| --- | --- | --- | --- |
| W1 | Architecture and module boundaries (layering, agent/tool split) | `repo_analysis/agents/**`, `repo_analysis/tools/**`, `repo_analysis/evidence/**` | A1-A13, B10 |
| W2 | SEO capability implementations: exploration / site model | `repo_analysis/site_model/**`, `measurement/**`, `output/**`, `repo_context/**`, `repo_analysis.py`, `cli.py`, `repo_analysis/README.md`, `tests/test_output_exploration.py` | B1, B2, B4-B9, B11-B13 |
| W3 | SEO capability implementations: on-page / technical checks, shared validation | `onpage/**`, `site_reports/**` | C1-C16 |
| W4 | Shared infrastructure, validation and exception handling | `keyword_research/**`, `infrastructure/**`, `sandbox/**`, `config/**` | K1-K13 |
| Main | Coordination, integration, docs | `docs/**`, cross-workstream follow-ups | I1-I4 |
| Review | Integration and structural review (independent, after W1-W4) | read-only | R1 |

`orchestrator.py` and `main.py` are not touched (audit K24: keep flat).

## Tasks

Priority: **P1** removes a defect-hiding construct, a layering violation or real duplication; **P2** splits an
oversized function; **P3** cosmetic but approved (docstrings, renames).

### W1: repo_analysis agents, tools, evidence

| ID | Pri | Task | Depends on | Acceptance |
| --- | --- | --- | --- | --- |
| A1 | P1 | Delete dead code: `_paths_for`, `schema_types_of`, `build_legacy_extraction_graph`, `extract_category`, `_descendant_literal`, `GENERIC_ANCHORS`; fix `repository_constants` docstring | - | grep finds no definition; tests green |
| A2 | P1 | Delete unused adapter registry in `framework_route_adapters.py` (`LAYOUT_PATTERNS` ... `get_adapter`, `FrameworkRouteAdapters.adapter`) | - | names gone; `FrameworkRouteAdapters.routes` intact; tests green |
| A3 | P1 | One `pointer_escape`; replace 9 inline/duplicate copies | - | `grep "replace('~', '~0')"` only in `source_index.py`; snapshot identical |
| A4 | P1 | Use `resolve_pointer` in `validate_observations` and `read_prior_report` | - | inline loops gone; error strings unchanged |
| A5 | P2 | `canonicals_redirects_agent` imports `FRONT_MATTER` from `page_inventory` | - | one definition |
| A6 | P2 | Rename `_parser` to `tree_sitter_parser` (alias kept); drop `_ts_parser` shim | - | shim gone |
| A7 | P1 | Move `fetch_baseline` to `tools/http/http_probe.py`; re-export from `runtime_observation` | - | importing `site_model_builder` no longer loads `legacy_llm_extractors` (with B10 + I1) |
| A8 | P1 | Move pure hosting/robots parsers out of agents into `tools/repository/hosting_rules.py` and `tools/content/robots_sitemap.py`; old names re-exported | A5 | no agent imports another agent module |
| A9 | P2 | Split `analyze_page_inventory` into per-record helpers; per-file counter replaces quadratic count | A5 | function < 50 lines; snapshot identical |
| A10 | P2 | Split `discover_routes` into 3 phases | - | snapshot identical |
| A11 | P2 | Extract `_link_components`, `_resolve_refs` from `build_element_index` | A6 | snapshot identical |
| A12 | P2 | Per-task validators + `VALIDATORS` dict in `gap_answer_validation` | - | messages byte-identical; tests green |
| A13 | P2 | `_excluded_dir_reason`, `_summarise` out of `snapshot_repository` | - | tests green |
| B10 | P1 | Lazy import of legacy helpers inside `evidence_bundle.query_evidence` | - | `python -X importtime` of runtime_observation shows no `legacy_llm_extractors` |

### W2: repo_analysis site model, measurement, output

| ID | Pri | Task | Depends on | Acceptance |
| --- | --- | --- | --- | --- |
| B1 | P1 | Delete dead `try/except` in `head_scope_for` (keep local rule); comment documents known bug | - | snapshot identical |
| B2 | P1 | `Builder.recipe` returns `RECIPES.get(...)` directly; comment documents known bug | - | snapshot identical |
| B4 | P1 | Delete dead code listed in audit B4 (incl. `HOSTING_FILES[:10]` and dead `ImportError` fallback) | - | snapshot identical |
| B5 | P1 | Move served-site HTTP probing into `measurement/served_probes.py`; re-export from `site_model_builder`; update one test patch target | - | `site_model_builder.py` has no urllib; tests green |
| B6 | P2 | Split `AssembleStage.__call__` into named steps (same order) | B4 | snapshot identical |
| B7 | P2 | Split `build_issues` into per-family helpers; `SOFT_404_RECIPE` constant | - | snapshot identical |
| B8 | P2 | Split `Attributor.attribute` into per-section methods (same order) | B11 | snapshot identical |
| B9 | P2 | Extract `start_preview` from `build_and_serve`; rename `prebuilt_allowed` to `prebuilt_mode` | - | tests green |
| B11 | P1 | One `CHROME`; `CMS_STACKS` aliases `CMS_FAMILIES` | - | one definition each |
| B12 | P3 | `Context.entry_components` set in `__init__`; drop duplicate `shells` assignment | - | snapshot identical |
| B13 | P3 | Fix stale module names in docstrings (not output strings) | - | - |

### W3: onpage, site_reports

| ID | Pri | Task | Depends on | Acceptance |
| --- | --- | --- | --- | --- |
| C1 | P1 | `platform_change` to `check_helpers`; `HEADERS_WHERE`/`headers_where` to `site_reports/head_recipes`; delete lazy shims | - | no check imports another check for these; no lazy-import shims |
| C2 | P1 | `CheckNode` gates on `self.check.depends_on`; delete `DEPENDS` | - | `DEPENDS` gone; snapshot identical |
| C3 | P1 | Delete dead code (audit C3 list) | - | grep clean |
| C4 | P1 | One `human_date`, `shingles`, `LOGOISH`, `bare_host` | - | one definition each (re-exports allowed) |
| C5 | P1 | `outcome` reuses `change_state` | - | - |
| C6 | P1 | One `strings_in(obj, skip)` walker | - | - |
| C7 | P1 | `page_headers(ctx)` in `check_helpers`, used by security + performance | C1 | - |
| C8 | P2 | `owns_site_items(ctx)` predicate in 4 checks | - | - |
| C9 | P2 | `is_broken` / `broken_link_change` helpers in accessibility check | - | change order unchanged |
| C10 | P2 | Split `check_page_plan.validate` into module functions (same raise order/messages) | C4 | tests green |
| C11 | P2 | Split `check_structured_data` | - | `test_structured_data` green; snapshot identical |
| C12 | P2 | Split `check_head_hygiene` | C8 | snapshot identical |
| C13 | P2 | Split `build_site` (mutating step named and documented) | - | snapshot identical |
| C14 | P2 | Pure `page_record` / `page_row` in `write_outputs` | - | snapshot identical |
| C15 | P2 | Split `ArticleValidator.__call__` (same raise order/messages) | C4 | `test_onpage_content` green |
| C16 | P3 | `add_target` imports `is_shell_file` directly | - | - |

### W4: keyword_research, infrastructure, sandbox

| ID | Pri | Task | Depends on | Acceptance |
| --- | --- | --- | --- | --- |
| K1 | P1 | One `refresh_access_token` for Google Ads + Search Console | - | `test_keyword_providers` green |
| K2 | P1 | `research_toolkit` uses `keyword_text.normalize` | - | one definition |
| K3 | P1 | `labs_intent`, `volume_kd_note` helpers (byte-identical strings) | - | - |
| K4 | P2 | `_enrich_serp` method | K3 | metric order unchanged |
| K5 | P1 | Module `attempt()` replaces 7 provider try/except copies; labels and truncation unchanged | - | error strings identical (pinned by a test) |
| K6 | P1 | One `CommandResult`, aliases kept | - | - |
| K7 | P3 | `docker_stdout` renamed `run_docker` | - | - |
| K8 | P1 | Pure `prepare_pr` out of `create_pr` | - | `test_sandbox_security` green |
| K9 | P3 | Protocols list the kwargs the code passes | - | - |
| K10 | P3 | Drop dead `selectable` re-export and `m` alias in `page_selection` | - | - |
| K11 | P1 | Delete dead `seasonal_peak_months` | - | - |
| K12 | P2 | One Trends batch constant | - | - |
| K13 | P1 | Remove pointless broad except in `skill_writer.system_message` | - | - |

### Main: integration and docs

| ID | Pri | Task | Depends on | Acceptance |
| --- | --- | --- | --- | --- |
| I1 | P1 | Switch remaining consumers to new homes: `source_lens` -> `tree_sitter_parser`; `site_model_builder`/`page_renderer`/`served_probes` -> `http_probe.fetch_baseline`; drop now-unused aliases that have no other importer | W1, W2 | grep: no `_parser` import outside element_index; legacy package not loaded by the site model |
| I2 | P3 | Docs: overview (DEPENDS), dependency-rules (git in `onpage/output/pr_publisher.py`, HTTP in `competitor_fetcher.py`, new modules), `repo_analysis/README.md` | W1-W4 | docs mention no removed name |
| I3 | P1 | Full verification: tests, import boundaries, behaviour snapshot, import-time check | all | see checklist |
| I4 | P1 | Remediation of anything R1 finds | R1 | checklist updated |
| R1 | P1 | Independent structural review of every touched module against the spec | W1-W4, I1 | findings resolved or recorded |

## Out of scope (recorded, not done)

B3 and the real fixes of B1/B2 (output changes; later fixed with user approval, see checklist follow-up); all DEFER/REJECT items in the audit, notably: merging look-alike
helpers with different semantics, splitting `keyword_research.py`, the legacy extractor internals, unifying `env_flag`
variants, narrowing broad excepts that silently fall back (behaviour change), moving `PIP_DEPS` to lazy loading.
