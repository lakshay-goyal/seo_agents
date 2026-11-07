# Remediation checklist (review 2)

> Historical document: written before the pipeline-aligned layout of [ADR 0004](../decisions/0004-pipeline-aligned-layout.md). Old paths map to new ones in [learning-layout-rename-map.md](learning-layout-rename-map.md).

Independent repository-wide review of the refactor recorded in [acceptance-checklist.md](acceptance-checklist.md),
against [architecture-spec.md](architecture-spec.md), [repository-audit.md](repository-audit.md) and
[refactoring-plan.md](refactoring-plan.md). Date: 2026-11-06. Status: **COMPLETE** (all feasible items done; open
items listed at the end).

## Method

1. Four read-only reviewers with fresh context, one per workstream scope (W1 repo_analysis agents/tools/evidence,
   W2 site model/measurement/output, W3 onpage/site_reports, W4 keyword_research/infrastructure/sandbox plus
   cross-cutting import, docs and registry checks). Each re-verified every plan task's checklist evidence (grep,
   AST, vulture, `python -X importtime`, `git diff HEAD` per split) and listed new findings.
2. The same four agents fixed their own findings in disjoint file sets; docs were edited only by the coordinator.
3. Round 2: the coordinator reviewed the full round-1 diff (78 files) and added boundary rules that lock the fixes in.
   Round 3: vulture sweep of `src/` (60% confidence), each hit checked against `src/`, `tests/`, `scripts/` and the
   `config/tool_mapping.py` registry.

Pre-review reference: tarball of `src/ tests/ docs/ scripts/` in the session scratchpad (the branch carries
uncommitted work, so `git diff` is not a usable baseline).

## Plan-task verdicts

All of A1-A13, B1-B13 (incl. follow-ups B1-B3), C1-C16 and K1-K13 were confirmed, except:

| Task | Verdict | Gap | Resolved by |
| --- | --- | --- | --- |
| K5 | PARTIAL | checklist said `attempt()` "used 9x"; there are 8 call sites (the 9th hit is the definition) | R-D11 |
| K12 | PARTIAL | "one Trends batch constant" but `5` was still defined in `trends.py`, `dataforseo.BATCH_LIMITS` and `keyword_research.TREND_GROUP` | R-D5 |
| B3 follow-up | PARTIAL | output effect not recorded: a known page's `discovered_by` also gains `'gap-suggested'` (it shares the manifest row's list) | R-B4 |
| B10 | OK, stale | its lazy import no longer mattered: nothing on the site-model / orchestrator path loads `evidence_bundle` | R-A3 |

## Remediation items

Priority: **P1** false claim, layering violation, real duplication, dead code, doc naming something that does not
exist; **P2** mixed responsibility; **P3** cosmetic / docs. Paths relative to `src/seo_agents/`.

### P1

| ID | Where | Fix | Done |
| --- | --- | --- | --- |
| R-A1 | `repo_analysis/tools/parsing/element_index.py` `TEXT_TAGS` | deleted (never read) | [x] |
| R-C1 | `site_reports/exploration_reports.py` `TEXT_TAGS` | deleted (never read) | [x] |
| R-B1 | `repo_analysis/output/exploration_writer.py` `load_evidence`; `output/__init__.py` re-exports | `load_evidence` deleted; `__init__` exports `load_exploration`, `write_exploration` only | [x] |
| R-B3 | `repo_analysis/site_model/site_model_workflow.py` `SiteModelWorkflow.stages`, `.build_graph` | deleted (module `STAGES`, `build_site_graph` kept) | [x] |
| R-D1 | `keyword_research/judge/gates.py` `is_variant` | deleted | [x] |
| R-D2 | `sandbox/host_pipeline.py` `PR_URL_RE` | deleted | [x] |
| R-D3 | `sandbox/container_entrypoint.py` re-export of `BUNDLE_DIR`, `directory_files`, `site_model_files` | line removed; `tests/test_sandbox_security.py` imports `report_bundle.site_model_files` | [x] |
| R-D8 | `keyword_research/judge/__init__.py` re-export of `JevClient` | removed (no importer on that path) | [x] |
| R-R3 | `infrastructure/seo_providers/http_cache.py` `JsonCache.hits` / `.misses` | write-only counters deleted | [x] |
| R-B2 | three identical no-redirect handlers (`http_probe.NoRedirect`, `link_checker._NoRedirect`, local class in `served_probes.fetch_text`) | `link_checker`, `served_probes` import `http_probe.NoRedirect` | [x] |
| R-C2 | `onpage/checks/technical/security_check.py` `bare()` (same as `check_helpers.bare_host` on its inputs) | uses `bare_host` | [x] |
| R-C3 | `onpage/content_studio/article_renderer.py` `LINK` = `content_validators.INLINE_LINK` | imports `INLINE_LINK` | [x] |
| R-C4 | `keyword_research/page_selection.py` `TITLE_SPLIT` = `site_reports/page_context_builder.TITLE_SPLIT` | imports it | [x] |
| R-D5 | Trends batch size defined 3x | `trends.BATCH = BATCH_LIMITS[EP_TRENDS]`; `keyword_research.TREND_GROUP = trends.BATCH` | [x] |
| R-A2 | `agents/gap_workers/gap_task_solver.finish`, `gap_result_applier.apply` lazily imported `site_model.url_manifest.substitute` (hidden agents -> site_model cycle) and repeated the URL list | `PLACEHOLDER`, `substitute` moved to `tools/routing/framework_route_adapters.py` (`url_manifest` imports them back); one `gap_task_solver.suggested_urls(route, group)` | [x] |
| R-A3 | `tools/http/initial_response.py`, `tools/http/runtime_observation.py` imported `origin` / `resolve_destination` from `evidence/` (tools -> evidence) | `origin`, `route_pattern`, `resolve_destination` moved to `tools/http/initial_response.py`; `evidence_bundle` imports them back; its legacy import is module-level again (importtime: 0 legacy modules on the site-model / orchestrator path) | [x] |
| R-C7 | `onpage/writer/content_writer.py` -> `content_studio/article_rules` -> `checks/check_helpers` (writer depended on content studio and checks) | `ARTICLE_LIMITS`, `render_article_limits` moved to `validation/content_policy.py`; `WEAK_ALT` to `validation/content_validators.py` | [x] |
| R-C5 | `docs/architecture/dependency-rules.md` "no cycles", "Known exceptions: none" | documents the two function-level `checklist.CHECKS` reads (`qa_consolidation_check`, `fact_check_freshness_check`); audit C-D6 extended | [x] |
| R-D4 | `README.md` names `run_onpage_graph` (does not exist) | now `run_legacy_extraction` | [x] |
| R-D12 | dependency-rules external-service table and ADR 0003 omitted `tools/http/http_probe.py` and `onpage/output/pr_publisher.py` | rows / text added | [x] |
| R-D11 | acceptance-checklist K5 count | corrected | [x] |

### P2

| ID | Where | Fix | Done |
| --- | --- | --- | --- |
| R-B5 | `repo_analysis/output/issue_ranking.py` (an SEO rule set under `output/`, spec §4) | moved unchanged to `site_model/issue_ranking.py`; `tool_mapping` string updated | [x] |
| R-C6 | `onpage/output/site_level_builder.py` (decides sitemap URLs, llms.txt need, duplicate conflicts under `output/`) | moved unchanged to `onpage/changes/site_level_builder.py`; `onpage_analysis`, `tool_mapping` updated | [x] |
| R-B6 | `site_model/site_model_builder.write_model` (file I/O in the model builder) | moved to `output/site_model_writer.py`; `AssembleStage` calls it | [x] |
| R-A4 | `agents/codebase/code_exploration_agent.py` `_headers_file/_json/_toml/_server` (pure parsers in an agent) | moved to `tools/repository/hosting_rules.py` as `headers_*` | [x] |
| R-B4 | B3 follow-up output effect undocumented | `expand_suggested_instances` docstring states it; see open items | [x] |
| R-C11 | single-user items in `onpage/checks/check_helpers.py` (`INTENTS`, `STAGES`, `ROLES`, `ADVICE_TOPICS`, `question_coverage`) | moved to their only user; `HYPOTHESIS` kept beside `RESEARCHED` (a value pair) | [x] |
| R-D10 | `tests/test_import_boundaries.py`: 3 rows duplicated the `infrastructure` row; several holding directions unenforced | duplicates removed; added `main`, `keyword_research`, `onpage`, `site_reports` -> `infrastructure` rows | [x] |
| R-R2 | round-1 fixes not protected against regression | 8 sub-package rules added (onpage `writer`/`validation`/`changes`/`structured_data`; repo_analysis `tools`/`agents`/`measurement`/`output`); documented in dependency-rules | [x] |

### P3

| ID | Where | Fix | Done |
| --- | --- | --- | --- |
| R-A5..A11 | gap-worker `TASKS` (deleted; `model_settings`/`tools` kept: shared agent convention), dead params `detect_sites(deps_for)`, `python_view_template(decl_file)`, stale module names in docstrings, `pointer_unescape` (3 copies), gap `resolve_pointer` renamed `_page_item` (lenient, different from `source_index.resolve_pointer`), function-local imports without a cycle | done as listed | [x] |
| R-B7..B12 | `CHROME` imported from `html_summary` directly; pointless lazy imports; `close_browsers` / `start_preview` docstrings (`start_preview` returns `None` on `OSError`, caller builds the identical `Served`); README tree (`HeadRecipeTool`, new modules); no-op `robots.txt` branch in `url_manifest.sitemap_urls_from_source` | done | [x] |
| R-C8..C10 | duplicate `SENTENCE`/`YEAR`/`_STR(S)` constants (one copy each now); stale banner numbers in 5 checks; 4 stale docstrings | done | [x] |
| R-D6, D7, D9 | forward-only `skill_writer.system_message`; unused `Decision` import; stale docstrings in `contracts.py`, `keyword_research.py`, `page_selection.py` | done | [x] |
| R-R1 | untracked `src/seo_agents/onpage/.ruff_cache/` inside the package | deleted | [x] |
| R-R4 | spec §4 residuals | `exploration_writer.Builder.structured_data/images` view rules and `site_model_builder.run_lighthouse/run_link_checks` recorded as accepted residuals in the spec | [x] |

## Gates (final run)

| Gate | Result |
| --- | --- |
| `uv run pytest -q -p no:cacheprovider` | 796 passed (788 before + 8 new sub-package boundary rules) |
| Behaviour snapshot (19 fixture sites, repo_analysis + offline onpage), diffed vs a baseline taken at the start of this review | 1,056 files; 0 differences after masking embedded Python tracebacks. 41 files differ only in the line numbers of the offline `RuntimeError: offline` traceback text that check errors embed (source layout, not behaviour); two baseline runs are identical |
| `uvx ruff check --select F src` | clean |
| `python -X importtime`: `legacy_llm_extractors` modules loaded by `site_model_builder`, `site_model_workflow`, `page_renderer`, `runtime_observation`, `served_probes` | 0 each |
| `orchestrator.py`, `main.py` | untouched |

## Open items (not done, explicit)

| Item | Why not done | Decision needed |
| --- | --- | --- |
| B3 follow-up aliasing: a known page's `discovered_by` gains `'gap-suggested'` because `assemble_page` shares the manifest row's list | Copying the list changes output JSON (`pages/<id>.json`, `routes.json`) | User: keep (documented) or copy the list so only the manifest row is marked |
| K20 `sandbox/container_entrypoint.ContainerEntrypoint` (no callers) | **Done 2026-11-06** in the verification/errors refactor ([soc-verification-errors.md](soc-verification-errors.md)), which rewrote `main.py` anyway; class and docstring references removed | - |
| C-D6 lazy `checklist.CHECKS` reads in `qa_consolidation_check` / `fact_check_freshness_check` | Passing the workflow's check order through graph state changes the state shape | Deferred (audit) |
| A-D12 `evidence/` imports the legacy extractor package | Evidence bundle is legacy-only tooling; moving `REPORT_FILES` / `validate_report` touches `sandbox` | Deferred (audit) |
| Other DEFER/REJECT items in the audit | Reasons re-checked by the reviewers; still valid | - |
