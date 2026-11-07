# Architecture specification (refactoring target)

> Historical document: written before the pipeline-aligned layout of [ADR 0004](../decisions/0004-pipeline-aligned-layout.md). Old paths map to new ones in [learning-layout-rename-map.md](learning-layout-rename-map.md).

Status: active, 2026-11-06. Companion documents: [repository-audit.md](repository-audit.md),
[refactoring-plan.md](refactoring-plan.md), [acceptance-checklist.md](acceptance-checklist.md).

No separate architectural brief was supplied with the refactoring goal, so this specification was written from the
goal statement, the existing architecture docs ([overview](../architecture/overview.md),
[dependency rules](../architecture/dependency-rules.md), [execution flow](../architecture/execution-flow.md), ADRs
0001-0003) and the code itself. Where the docs and code disagree, the code is the source of truth and the docs are
updated.

## 1. Goals

1. Every SEO capability has one obvious home (feature-first layout, ADR 0001).
2. Each module has one responsibility; functions read top to bottom and stay small enough to review.
3. Business rules are separate from I/O (filesystem, subprocess, HTTP, model calls) so they are testable offline.
4. Dependencies point one way: composition roots -> features -> shared read side / infrastructure -> config/runtime.
5. Execution flow is discoverable from one file per stage (orchestrator, `*_analysis.py` workflow classes).

## 2. Non-goals and hard constraints

- No behaviour change: output JSON/CSV/HTML, prompts (`config/prompts/**`), model tiers, algorithms, env variables,
  CLI flags, LangGraph node names, and public class/function names stay the same. Known behaviour bugs are
  documented, not silently fixed.
- No new SEO features, logging/observability layers, or evaluation systems.
- No rewrite. Changes are incremental moves, extractions and deletions of dead code.
- No pattern for its own sake. A class, Protocol, registry or factory is added only when there are at least two real
  implementations or it removes real duplication.

## 3. Target layout

```
src/seo_agents/
  main.py, orchestrator.py   composition roots (host CLI, container pipeline)
  sandbox/                   Docker sandbox, clone, PR publish, container entrypoint, report bundle
  repo_analysis/             stage 3: exploration -> seo_reports/{repo_context.json, site_model/, exploration/}
  keyword_research/          stage 4: keyword research -> seo_reports/keywords/
  onpage/                    stage 5: on-page + technical checks, content studio -> seo_reports/onpage/
  site_reports/              read-only access to seo_reports/ shared by stages 4 and 5
  infrastructure/            adapters to external services: llm/, seo_providers/, typesafe/
  config/                    settings and static data: models, tool mapping, prompts, signal profiles, env settings
  runtime/                   process-wide helpers: step logger, LangGraph reducers
```

This layout is already in place (ADR 0001). The refactor works **inside** these packages.

## 4. Responsibility rules

| Kind of code | Lives in | Must not |
| --- | --- | --- |
| Stage workflow (LangGraph wiring, node order) | `<stage>/<stage>_analysis.py` or `keyword_research.py` | contain parsing or scoring rules inline when a helper module exists |
| SEO rule / check | `onpage/checks/{on_page,technical}/`, `repo_analysis/agents/**`, `keyword_research/judge/` | open sockets, spawn processes, call models directly (go through injected writer/toolkit) |
| Parsing / extraction of source files | `repo_analysis/tools/**` | write report files |
| Report writing | `*/output/` | decide SEO rules |
| External service call | `infrastructure/**`, `repo_analysis/measurement/` (local server, Playwright, Lighthouse), `sandbox/` | contain SEO rules |
| Static settings / tables | `config/` | import feature packages |

Shared helpers: a helper used by two or more modules of one package lives in that package's helper module (e.g.
`onpage/checks/check_helpers.py`); a helper used across packages lives in the lowest layer both may import.

Accepted residuals (review 2, recorded rather than moved): `repo_analysis/output/exploration_writer.py`
`Builder.structured_data` (recommended schema types per URL) and `Builder.images` (DPR overserve / LCP-candidate flag)
derive two small view fields inside the writer; `site_model/site_model_builder.py` still orchestrates the Lighthouse
and link-check runs (`run_lighthouse`, `run_link_checks`). Moving them would split one-line rules from the only view
that uses them.

## 5. Dependency rules

Unchanged from [dependency-rules.md](../architecture/dependency-rules.md) and enforced by
`tests/test_import_boundaries.py`. Any new cross-package import must respect that table.

## 6. Pattern guidance (candidates, use only where justified)

| Pattern | Where it is already justified | Do not add |
| --- | --- | --- |
| Pipeline | orchestrator (6 steps), each stage's LangGraph | extra pipeline layers inside checks |
| Registry | `onpage/checks/checklist.py` `CHECKS`; `config/tool_mapping.py`; `repo_analysis` `DETERMINISTIC_AGENTS`; framework route adapters | registries with one entry |
| Strategy | `OnpageCheck` subclasses; framework route adapters; keyword `ResearchToolkit` / `KeywordGenerator` / `KeywordJudge` Protocols | Protocols with a single implementation and no test fake |
| Adapter | `infrastructure/**` | wrappers that only forward calls |
| Template method | `SkillWriter` repair loop shared by `ContentWriter` and `KeywordWriter` | deep inheritance chains |
| Factory | `ChatModelFactory`, constructor defaults for injected collaborators | factories for plain data objects |

## 7. Quality bar for touched code

- Functions longer than ~80 lines are split only when the parts have names a reader would look for.
- One copy of each helper; duplicates are merged into the lowest shared module.
- No dead code: functions/classes without callers in `src/`, `tests/` or `scripts/` are removed.
- Broad `except Exception` is acceptable only at isolation boundaries (one agent/check/page must not fail the run)
  and must record the error, not swallow it silently.

## 8. Verification

Each change must pass:

1. `uv run pytest -q` (781 tests at the start of this refactor).
2. Behaviour snapshot: repo_analysis + onpage (offline, model calls fail closed) on all 19 fixture sites in
   `tests/fixtures/sites/`, normalised for timestamps/ports/timings, diffed against the pre-refactor baseline:
   zero differences.
3. `tests/test_import_boundaries.py` and `tests/test_tool_mapping.py` (included in 1).
