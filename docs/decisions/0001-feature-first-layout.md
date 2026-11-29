# ADR 0001: Feature-first package layout

Status: accepted (2026-11). Package and class names below are historical: superseded by [ADR 0004](0004-pipeline-aligned-layout.md).

## Context

The package grew stage by stage. By November 2026 the layout mixed two styles:

- feature packages (`repo_analysis/`, `keyword_research/`, `onpage/`, `sandbox/`), and
- technical buckets at the top level (`lib/` for settings and prompts, `llm/` for the model layer, `utils/` for
  everything else, including JSON parsing, env settings and prompt file loading).

Inside `onpage/checks/` all 21 checks sat side by side, so it was hard to see which ones are content work and
which are technical SEO. `onpage/content/` held the competitor research and article writer under a name that
did not say what it does.

A new developer had to read several folders to answer "where does X live?".

## Decision

Organise by feature first, and keep the few cross-cutting packages small and named for their role:

- One package per pipeline stage: `repo_analysis` (step 3), `keyword_research` (step 4), `onpage` (step 5),
  plus `sandbox` for the container and PR.
- `onpage/checks/` keeps the framework files (`base_check.py`, `check_helpers.py`, `checklist.py`,
  `qa_consolidation_check.py`) and splits the checks into `on_page/` and `technical/`.
- `onpage/content` becomes `onpage/content_studio`.
- `lib/` becomes `config/` (models, tool mapping, prompts, signal profiles, and `env_settings.py` /
  `prompts/prompt_files.py` from `utils/`).
- `utils/` is split: logging and LangGraph reducers go to `runtime/`; `json_parsing.py` goes to
  `infrastructure/llm/` (it parses model output).
- Shared read access to `seo_reports/` moves to `site_reports/` (ADR 0002); external-service adapters move to
  `infrastructure/` (ADR 0003).

### Technical checks stay in the on-page workflow

Technical checks (indexability, crawlability, security, performance, ...) were not moved into their own
workflow. `QaConsolidationCheck` runs last and deduplicates changes across **all** earlier checks (for example a
canonical fix proposed by both `technical` and `indexability`), applies the scope gate, and writes one checklist
per page into one `seo_reports/onpage/` folder. Splitting the workflow would mean two output folders, two QA
passes, and duplicate proposals in the PR. The split is therefore by folder only (`checks/technical/`), not by
workflow.

### What was deliberately left unchanged

- `repo_analysis/` internal layout (agents, tools, measurement, site_model, output). It has its own README, many
  tests, and file paths that appear in output JSON and prompts. Moving it would risk behaviour changes for no
  reader benefit.
- `seo_agents/__init__.py` still calls `load_dotenv()` at import time. Several entry points (CLI, container
  entrypoint, `python -m` stages, tests) rely on `.env` being loaded by importing the package. Removing the side
  effect would change runtime behaviour, so it stays until those entry points load settings explicitly.
- Class names, LangGraph node names, environment variables and output formats are unchanged.

## Consequences

- Each capability has one obvious home; see the table in `docs/architecture/overview.md`.
- Import paths changed. Callers outside the package (scripts, notebooks) using `seo_agents.lib`, `seo_agents.llm`,
  `seo_agents.utils`, `seo_agents.onpage.content` or `seo_agents.keyword_research.providers` must update.
- `config/tool_mapping.py` stores tool classes as `'module:Class'` strings, so moved modules had to be updated there
  too; `tests/test_tool_mapping.py` catches a missed one.
