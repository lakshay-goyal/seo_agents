# Dependency rules

Which package may import which, where external services are called, and how to extend the on-page stage.
Paths are relative to `src/seo_agents/`.

## Allowed import directions

| Package | May import | Must not import |
| --- | --- | --- |
| `main.py` | `sandbox`, `runtime` | features directly |
| `orchestrator.py` | `sandbox`, `repo_analysis`, `keyword_research`, `onpage`, `runtime` | - |
| `sandbox` | `orchestrator` (entrypoint only), `repo_analysis` report contracts, `runtime` | `keyword_research`, `onpage` |
| `repo_analysis` | `infrastructure`, `config`, `runtime` | other features |
| `keyword_research` | `site_reports`, `infrastructure`, `config`, `runtime` | `onpage` |
| `onpage` | `site_reports`, `keyword_research` (contracts, evidence toolkit), `infrastructure`, `config`, `runtime` | - |
| `site_reports` | `config`, `runtime` | any feature package |
| `infrastructure` | `config`, `runtime` (and other `infrastructure` modules) | any feature package |
| `config`, `runtime` | standard library / third-party only | any feature package |
| `errors` | `runtime` | any feature package, `infrastructure`, `config`, `verification` |
| `verification` | `errors`, `runtime` | any feature package, `infrastructure`, `config` |

"Feature package" means `repo_analysis`, `keyword_research`, `onpage`, `sandbox`.

The table describes the intended direction. Only the rules below are enforced, by
`tests/test_import_boundaries.py`, which parses imports (including imports inside functions) and fails on:

- `main.py` importing `repo_analysis`, `keyword_research`, `onpage` or `site_reports`
- `repo_analysis` importing `keyword_research`, `onpage`, `site_reports` or `sandbox`
- `keyword_research` importing `onpage`, `repo_analysis` or `sandbox`
- `onpage` importing `repo_analysis` or `sandbox`
- `sandbox` importing `keyword_research` or `onpage`
- `site_reports` importing a feature package or `infrastructure`
- `infrastructure` importing a feature package (`infrastructure/llm` may use `config` and `runtime`)
- `config` or `runtime` importing a feature package or `infrastructure`
- `errors` importing a feature package, `infrastructure`, `config` or `verification`; `verification` importing a
  feature package, `infrastructure` or `config`
- `onpage/checks/on_page` or `onpage/checks/technical` importing `onpage/content_studio`
- `onpage/writer`, `onpage/validation`, `onpage/changes` or `onpage/structured_data` importing `onpage/checks`,
  `onpage/content_studio` or `onpage/output` (and `validation` importing `writer`)
- `repo_analysis/tools` importing `agents`, `evidence`, `site_model`, `measurement` or `output`;
  `repo_analysis/agents` importing `site_model`, `output` or `measurement`; `repo_analysis/measurement` importing
  `agents`, `site_model`, `output` or `evidence`; `repo_analysis/output` importing `agents`

Not enforced: `config/tool_mapping.py` names feature classes as `'module:Class'` strings (a registry, resolved
lazily), the `orchestrator.py` row, and the rest of the "May import" columns; `sandbox` reaching
`keyword_research` / `onpage` transitively through `orchestrator` is allowed.

`onpage` depending on `keyword_research` is allowed (one direction only): `onpage/content_studio/` uses
`keyword_research.contracts.Market`, `keyword_research.evidence.ProviderResearchToolkit` (for live SERP results) and
`keyword_research.evidence.metrics_compute`.

Inside `repo_analysis`, agents (`agents/**`) import parsers from `tools/**`, never from another agent; pure
text parsers shared by several agents live in `tools/` (for example `tools/repository/hosting_rules.py` for hosting
redirects and response headers, `tools/content/robots_sitemap.py`). `tools/` never imports `agents/`, `evidence/`,
`site_model/`, `measurement/` or `output/`; agents and `measurement/` never import `site_model/` or `output/`
(enforced). Issue ranking (an SEO rule set) lives in `site_model/issue_ranking.py`; `output/` only writes files. Inside `onpage`, `writer/`, `validation/`, `changes/` and `structured_data/` are building blocks: they never import
`checks/`, `content_studio/` or `output/` (enforced). Content limits (`LIMITS`, `ARTICLE_LIMITS`) live in
`validation/content_policy.py`, shared regexes (`WEAK_ALT`, `YEAR`, `SENTENCE_SPLIT`, `INLINE_LINK`) in
`validation/content_validators.py`, and site-level change building in `changes/site_level_builder.py`. Shared change builders (`platform_change`,
`page_headers`, `owns_site_items`, ...) live in `checks/check_helpers.py` and hosting tables (`HEADERS_WHERE`,
`REDIRECT_WHERE`, ...) in `site_reports/head_recipes.py`. A check may reuse another check's pure predicates in one
direction only (`technical_check` -> `indexability_check` robots helpers, `page_plan_check` ->
`heading_structure_check.primary_h1`, and `qa_consolidation_check` reads the checks it consolidates); no other
cycles.

Known exceptions: `checks/qa_consolidation_check.py` (`check_qa`) and
`checks/on_page/fact_check_freshness_check.py` import `checks/checklist.CHECKS` inside a function. `checklist` imports
both modules, so these function-level imports are the only import cycles in `onpage`; both read the global `CHECKS`
rather than the workflow's `checks=` tuple (audit C-D6, deferred because fixing it changes the graph state shape).
No package-level exception exists. The framework head-recipe table (`config/framework_head_recipes.py`) is shared data, so both
`repo_analysis` and `site_reports/head_recipes.py` import it from `config`. An exception would be added as a
`(module, imported)` pair to `ALLOWED` in the test (a test fails if an entry no longer matches a real import).

## Where external services are integrated

| Service | Module | Used by |
| --- | --- | --- |
| OpenRouter (all LLM calls) | `infrastructure/llm/` (`ChatModelFactory`, `get_chat_model`, tiers, prompt caching, backoff, usage/cost, `SkillWriter` repair loop) | gap workers, legacy extractors, `KeywordWriter` and `ContentWriter` (both subclass `skill_writer.SkillWriter`) |
| DataForSEO | `infrastructure/seo_providers/dataforseo.py` | `keyword_research/evidence/research_toolkit.py`; content studio SERP via the toolkit |
| Google Ads Keyword Planner | `infrastructure/seo_providers/google_ads.py` | research toolkit |
| Google Search Console | `infrastructure/seo_providers/search_console.py` | research toolkit |
| Autocomplete questions | `infrastructure/seo_providers/questions.py` | research toolkit |
| Google Trends | `infrastructure/seo_providers/trends.py` | research toolkit |
| HTTP transport + JSON cache for providers | `infrastructure/seo_providers/http_cache.py` (`HttpTransport`, `JsonCache`) | all providers |
| TypeSafe Jev | `infrastructure/typesafe/jev_client.py` | `keyword_research/judge/keyword_judge.py` |
| Docker | `sandbox/runners/docker_sandbox.py` | `main.py` |
| git clone / commit / push, GitHub PR | `sandbox/git/repository_clone.py`, `sandbox/git/pull_request.py` | orchestrator step 1, publish phase |
| git commit / push of `seo_reports/onpage/` (`onpage --publish`) | `onpage/output/pr_publisher.py` | `python -m seo_agents.onpage --publish` only |
| Served-site HTTP probes (canonical host, robots/sitemap, served files) | `repo_analysis/measurement/served_probes.py` | site model (`probe_site`, `live_sitemap_urls`) |
| Served-site HTTP baseline (one URL per isolated worker, redirects recorded) | `repo_analysis/tools/http/http_probe.py` (`fetch_baseline`) | site model, `measurement/page_renderer.py`, `measurement/served_probes.py` |
| Playwright rendering | `repo_analysis/measurement/page_renderer.py` | site model |
| Lighthouse CLI / PageSpeed Insights API | `repo_analysis/measurement/lighthouse_audit.py` | site model |
| Competitor page fetch, DuckDuckGo HTML fallback | `onpage/content_studio/competitor_fetcher.py` | `CompetitorResearch`, `ArticleStudio` |

Credentials come from environment variables (loaded from `.env` by `seo_agents/__init__.py`). The host forwards
only allowlisted names into the container (`main.forward_env`).

## How dependencies are injected

Workflows take their collaborators as constructor arguments and build the real ones only when an argument is
omitted. Tests pass fakes, so the suite runs offline.

| Class | Constructor | Default when omitted |
| --- | --- | --- |
| `OnpageAnalysisWorkflow` | `(writer=None, checks=CHECKS, research=None, studio=None)` | `ContentWriter()`, `CompetitorResearch()`, `ArticleStudio(research)` |
| `KeywordResearchWorkflow` | `(toolkit=None, generator=None, judge=None, *, targets=None, concurrency=None)` | built lazily on first use: `ProviderResearchToolkit`, `LlmKeywordGenerator`, `JevKeywordJudge` |
| `ContentWriter` | `(model_factory=None, tier=None, attempts=None)` | `model_factory(tier, label, temperature)` -> `infrastructure.llm.get_chat_model` |
| `CompetitorResearch` | `(fetcher=None, serp=None, ...)` | `CompetitorFetcher()`, `SerpSource()` |
| `ArticleStudio` | `(research, *, count=None, planner=None, article_writer=None)` | `ArticlePlanner()`, `ArticleWriter()` |

`keyword_research/contracts.py` defines the Protocols `ResearchToolkit`, `KeywordGenerator` and `KeywordJudge`;
any object with those methods can be injected.

## Recipe: add an on-page or technical check

1. **Class.** Create `onpage/checks/on_page/<name>_check.py` (content) or `onpage/checks/technical/<name>_check.py`
   (technical). Subclass `OnpageCheck` from `onpage/checks/base_check.py` and set:
   - `name`: node name and result key (e.g. `'image_captions'`)
   - `skill`: prompt/doc folder name (e.g. `'image-captions'`)
   - `uses_model`: `True` only if it calls the writer
   - `depends_on`: checks that must be `done` for the page first
   - `run(self, ctx, prior, writer)`: return `check_helpers.result(...)`. `ctx` is the page context from
     `site_reports`; `prior` holds earlier check results for that page. Never read client source.
2. **Register.** Add an instance to `CHECKS` in `onpage/checks/checklist.py`, **before** `QaConsolidationCheck()`
   (it must stay last) and after every check listed in `depends_on`.
3. **Prompt (model checks).** Write `config/prompts/onpage/<skill>/SKILL.md`; `ContentWriter.write(skill, packet,
   validate, schema)` loads it. Deterministic checks keep a SKILL.md there as documentation.
4. **Model tier (model checks).** Add `'onpage.<skill>': AgentModelSettings(tier='small', ...)` to `AGENT_MODELS`
   in `config/models.py`. Deterministic checks must have no entry.
5. **Tools.** Add `'onpage.<name>': (...)` to `AGENT_TOOLS` in `config/tool_mapping.py`
   (usually `('change_operations',)`, plus `'content_writer', 'content_validators'` for model checks).
6. **Test.** Add a test with a fake model (`FakeModel` in `tests/test_onpage.py` is passed via `ContentWriter(model_factory=...)`) and a hand-built `ctx`.
   `tests/test_tool_mapping.py` already fails if step 3, 4 or 5 is missing.
