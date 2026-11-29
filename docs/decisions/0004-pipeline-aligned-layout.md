# ADR 0004: Pipeline-aligned layout, precise names, factories

Status: accepted (2026-11-06). Supersedes the package and class names of ADRs 0001-0003 (their reasoning still holds).

## Context

The repository is also a learning project: its owner reads it to understand how an SEO agent is built. The
feature-first layout (ADR 0001) grouped code by feature, but many names did not say what the code does:

- `repo_analysis/agents/` held 17 deterministic, regex/AST-based collectors (no model) next to LLM gap workers and a
  deprecated LLM pipeline; `tools/` held libraries; `evidence/` was legacy-only.
- `onpage/` held on-page checks, technical checks, quality gates, article generation and git publishing.
- `sandbox/` held the container, git clone, PR publishing and the report bundle.
- Bottom layers had vague names (`runtime/`, `infrastructure/`, `config/models.py`, `tool_mapping.py`).
- Families of interchangeable classes were chosen through tuples, lambdas and if/else spread over the code.

## Decision

1. **Top-level folders follow the pipeline**: `docker_sandbox/` (steps 0-2) -> `seo_pipeline/` (the 6 steps) ->
   `codebase_exploration/` (3) -> `keyword_research/` (4) -> `seo_optimization/` (5) -> `report_publishing/` (6 +
   publish). Below them: `exploration_report_reader/`, `external_service_clients/`, `shared/`.
2. **SEO area is visible in the tree**: exploration collectors live in `site_inventory_signals/`,
   `on_page_seo_signals/`, `technical_seo_signals/`, `off_page_seo_signals/`; step-5 checks in
   `on_page_seo_checks/`, `technical_seo_checks/`, `quality_assurance_checks/`.
3. **Names say what the code does** (PEP 8: classes PascalCase, everything else snake_case). Deterministic classes
   are `*Collector` / `*Builder` / `*Writer` / `*Check`; only model-driven code is called LLM-something. A file's
   name is its main class in snake_case. Cryptic import aliases (`as v`, `as ops`, `as sm`, ...) were removed.
4. **Factories own every interchangeable family**: `CommandRunnerFactory`, `SeoStageWorkflowFactory`,
   `SeoSignalCollectorFactory`, `SeoCheckFactory`, `KeywordResearchComponentFactory`, `KeywordDataProviderFactory`
   (plus the existing `ChatModelFactory`). Each holds one readable registry and the run order.
5. **Dependency inversion**: the orchestrator receives the stage factory; each workflow receives its collectors,
   checks or components through the constructor and falls back to its factory.
6. **Behaviour and data contracts do not change**: collector / check `name` keys, JSON written to `seo_reports/`
   (including the `seo_reports/onpage/` folder name), env vars, CLI flags and prompt content stay as they were.

## Consequences

- A reader can follow a run from `seo_pipeline/seo_pipeline_orchestrator.py` and find any step by folder name.
- Adding a collector or a check means one class plus one line in its factory registry.
- `python -m seo_agents.repo_analysis` / `python -m seo_agents.onpage` became `python -m seo_agents.codebase_exploration`
  / `python -m seo_agents.seo_optimization`.
- Verified with the full test suite and a hermetic snapshot of all 19 fixture sites (explore + keywords + on-page)
  compared with the pre-refactor code: identical apart from the package name in the review-aid HTML comment.
- Old -> new names: [`docs/refactoring/learning-layout-rename-map.md`](../refactoring/learning-layout-rename-map.md).
- Per-module SOLID review (all 425 modules): [`docs/refactoring/solid-module-review.md`](../refactoring/solid-module-review.md).
- The four large parsing modules (`element_index.py` 1924 lines, `framework_route_adapters.py`, `source_lens.py`,
  `value_attribution.py`) became packages of single-purpose modules, with `SourceFileParserFactory`,
  `DataFileStringExtractorFactory` and `FrameworkRouteAdapterFactory` for their key-based dispatch.
- There is no off-page proposal check (off-page signals are only collected).
