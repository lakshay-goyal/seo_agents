# SEO Agents

Explores any website repository — Next/Nuxt/SvelteKit/Astro/Remix/Gatsby, React/Vue/
Svelte/Angular SPAs, Shopify themes, WordPress themes, Hugo/Jekyll/Eleventy, Django,
Flask, Laravel, Rails, Express, ASP.NET Razor, Ghost or plain HTML — and produces one
edit-ready JSON model of the site for an SEO execution agent. Every value carries where
it came from and exactly where to change it. A reports PR is opened through the sandbox.

Design: [`docs/seo-agents-analysis.html`](docs/seo-agents-analysis.html). Output contract:
[`docs/site-model.md`](docs/site-model.md). Run log, Langfuse traces and evaluations of a run:
[`docs/observability-and-evals.md`](docs/observability-and-evals.md).

## Architecture at a glance

Folders are named after the pipeline step they implement, and are listed here in the order a run uses them.

```
src/seo_agents/
├── main.py                         HOST: `seo-agents <github-url>` -> verify input -> start Docker sandbox -> run 2 phases
├── docker_sandbox/                 steps 0-2: the isolated container the whole run happens in
│   ├── command_runners/            CommandRunner interface + CommandRunnerFactory ('docker' | 'local')
│   ├── host_side_sandbox_runner.py         HostSideSandboxRunner: copy sources in, run analyze + publish phases
│   ├── container_runtime_provisioner.py    pip / Playwright / Lighthouse inside the container
│   ├── container_phase_entrypoint.py       runs INSIDE the container: analyze | publish | all
│   ├── git_repository_cloner.py            step 1: GitRepositoryCloner (fresh clone + commit SHA)
│   └── repository_dependency_installer.py  step 2: npm / pnpm / yarn / bun install (only with --build)
├── seo_pipeline/                   the 8 in-container steps, one method each (read this first)
│   ├── seo_pipeline_orchestrator.py        SeoPipelineOrchestrator: clone -> install -> explore -> keywords -> optimize -> offpage -> bundle -> evaluate
│   ├── seo_pipeline_state.py               SeoPipelineState: what each step reads and writes
│   └── seo_stage_workflow_factory.py       SeoStageWorkflowFactory: builds every step's workflow (swap it in tests)
├── codebase_exploration/           step 3: CodebaseExplorationWorkflow -> seo_reports/{repo_context.json, site_model/, exploration/}
│   ├── seo_signal_collectors/      17 deterministic collectors grouped by SEO area + SeoSignalCollectorFactory
│   │   ├── site_inventory_signals/ project profile, routes
│   │   ├── on_page_seo_signals/    page inventory, source keyword candidates, structured data
│   │   ├── technical_seo_signals/  sitemap/robots, canonicals, hreflang, rendering, performance, mobile, HTTPS, AI search
│   │   └── off_page_seo_signals/   brand/entity signals, local business presence, shareable link assets
│   ├── source_code_analysis/       libraries: repository snapshot, element index (parsing), route discovery, page content, text scanners
│   ├── live_site_measurement/      build + serve the site, render pages, Lighthouse, link checks, live probes
│   ├── site_model/                 page-centric model: URL manifest, source lens, served-value attribution
│   ├── llm_gap_resolution/         LlmGapResolver: small-model tasks for what code could not resolve
│   ├── exploration_report_writers/ write repo_context.json, site_model/, sharded exploration/
│   └── deprecated_llm_category_extractors/  old opt-in LLM pipeline (SEO_RUN_LLM_AGENTS=1)
├── exploration_report_reader/      read side of seo_reports/ used by steps 4 and 5 (loader, per-page context)
├── keyword_research/               step 4: KeywordResearchWorkflow -> seo_reports/keywords/
│   ├── keyword_research_component_factory.py   default toolkit / generator / judge
│   ├── keyword_data_collection/    KeywordDataProviderFactory + KeywordDataAggregator (DataForSEO, Ads, GSC, Trends, autocomplete)
│   ├── keyword_candidate_generation/  LLM proposes keywords (business profile, candidates)
│   ├── keyword_evaluation/         hard gates -> Jev judgments -> decision table -> composite score
│   ├── keyword_page_assignment/    KeywordToPageAssigner: one primary per page, no cannibalization, clusters
│   └── keyword_report_output/      KeywordReportWriter: CSV + keyword_map.json
├── seo_optimization/               step 5: SeoOptimizationWorkflow -> seo_reports/onpage/ (proposals, never edits)
│   ├── seo_check_framework/        BaseSeoCheck + SeoCheckFactory (21 checks, fixed run order)
│   ├── on_page_seo_checks/         10 content checks: intent, keyword placement, page plan, headings, alts, ...
│   ├── technical_seo_checks/       9 technical checks: indexability, crawlability, hreflang, security, performance, ...
│   ├── quality_assurance_checks/   fact check of proposals, then QA consolidation (always last)
│   ├── change_proposals/           change schema, site-wide changes, expected-page preview
│   ├── llm_content_writer/  content_validation/  json_ld_structured_data/   building blocks the checks use
│   ├── new_article_generation/     competitor research + new blog articles
│   └── optimization_report_output/ write seo_reports/onpage/ (+ optional git publish)
├── off_page_seo/                   step 6: OffPageSeoWorkflow -> seo_reports/offpage/ (opportunities, drafts, ledger; never sends)
│   ├── site_intelligence/          client profile from seo_reports/, business / search / link-profile competitors
│   ├── opportunity_discovery/      9 strategies: competitor gap, resource pages, broken links, unlinked mentions, digital PR,
│   │                               guest contributions, partnerships, business citations, community distribution
│   ├── publisher_inspection/       HTML parsing + observed publisher signals (editorial, transparency, spam footprints)
│   ├── opportunity_evaluation/     dedup, 6 weighted credibility factors, spam-risk rules, page matching, action categories
│   ├── outreach_preparation/       public contact routes, evidence packet, template / model drafts, validator
│   ├── outreach_ledger/            JSON ledger + state machine, execution gate (approval, opt-out, cooldown), senders
│   ├── backlink_monitoring/        live link verification: present, rel, noindex, canonical, changed, lost
│   └── performance_measurement/    funnel, verified links, GA4 referrals, Search Console before/after (correlation only)
├── report_publishing/              step 7 + publish phase: report bundle, commit budget, PR body, GitHub PR
├── agent_evaluation/               step 8: evaluate the run -> <run folder>/evaluation/ (never part of the PR)
│   ├── agent_run_record/           AgentRunRecord: the run as evaluators see it; loader; SyntheticRunBuilder for tests
│   ├── evaluation_framework/       BaseEvaluator, EvaluatorFactory, EvaluationRunner
│   ├── trajectory_evaluators/      deterministic evaluators over the run LOG (steps, nodes, tools, model calls, cost, safety)
│   ├── report_output_evaluators/   deterministic evaluators over the REPORTS (integrity, constraints, consistency)
│   ├── llm_judge/                  LlmJudge, rubrics, evidence packets, AgentPerformanceAdvisor (improvement plan)
│   ├── llm_judge_evaluators/       evaluators that ask the judge (relevance, quality, faithfulness, trajectory)
│   └── evaluation_report_output/   evaluation_report.json + .md
├── agent_observability/            AgentRunObservability: start / end the logging of one run; ToolCallInstrumentor
├── external_service_clients/       adapters: openrouter_llm/, keyword_data_apis/, typesafe_jev/, off_page_data_apis/,
│                                   langfuse_tracing/ (self-hosted Langfuse: trace sink + score publisher)
├── utils/                          settings, read by every layer (imports nothing from seo_agents)
│   ├── config.py                   every non-credential setting with its value + readers (setting_text, setting_int, ...)
│   └── env_config.py               the credentials from .env (one accessor each, read at call time) + .env loading
└── shared/                         bottom layer used by everything
    ├── config/                     model per agent, tool registry, prompts/, signal_profiles/
    ├── errors/                     exception types, exit codes, error reporting helpers
    ├── precondition_verifiers/     GitHub / environment / input checks (run before work starts)
    ├── observability/              structured run log: AgentRunEvent, AgentRunLogger, sinks, SecretRedactor
    ├── exploration_contract/       the seo_reports/ contract both sides import: page field records (value, method,
    │                               edit, confidence) + edit kinds; exploration signals (collector results, site.json summary)
    └── workflow_support/           step logger, LangGraph state reducers, ordered rule chain helper, UTC timestamps,
                                    on-disk JSON cache, www-less host names
```

Off-page SEO: signals about the client are collected during exploration (`off_page_seo_signals/`); step 6
(`off_page_seo/`, [README](src/seo_agents/off_page_seo/README.md), [ADR 0005](docs/decisions/0005-off-page-seo-stage.md))
finds and judges external link opportunities, prepares approval-gated outreach and verifies real placements.

### Learning path

1. `seo_pipeline/seo_pipeline_orchestrator.py` — the whole run on one screen.
2. `seo_pipeline/seo_stage_workflow_factory.py` — which class does each step.
3. Each stage's own README: [`codebase_exploration/`](src/seo_agents/codebase_exploration/README.md),
   [`keyword_research/`](src/seo_agents/keyword_research/README.md),
   [`seo_optimization/`](src/seo_agents/seo_optimization/README.md),
   [`off_page_seo/`](src/seo_agents/off_page_seo/README.md).
4. Every package `__init__.py` lists its files in reading order.
5. [`docs/observability-and-evals.md`](docs/observability-and-evals.md) — how a run is logged, traced in Langfuse and
   evaluated (deterministic evaluators + LLM judge), and how to add an evaluator.
6. [`docs/refactoring/solid-module-review.md`](docs/refactoring/solid-module-review.md) — every module with its SOLID verdict.

### Patterns used

| Pattern | Where |
| --- | --- |
| Factory (pick a class by key) | `CommandRunnerFactory`, `SeoStageWorkflowFactory`, `SeoSignalCollectorFactory`, `SeoCheckFactory`, `KeywordResearchComponentFactory`, `KeywordDataProviderFactory`, `SeoOptimizationNodeFactory`, `ChatModelFactory` |
| Template method / base class | `BaseSeoSignalCollector`, `BaseSeoCheck`, `CommandRunner`, `ValidatedSkillWriter` |
| Dependency injection | orchestrator gets the stage factory; workflows get their collectors / checks / components via the constructor |
| Single responsibility | one step per orchestrator method; PR publishing split into planner, body renderer, path scrubber, publisher |
| Ordered rule chain (Chain of Responsibility) | a priority list of small rule objects (`name`, `matches`, `result` / `apply`) in a `*_RULES_IN_PRIORITY_ORDER` tuple; `first_matching_rule()` (`shared/workflow_support/ordered_rule_chain.py`) returns the first rule that matches: `PREVIEW_SERVER_FLAG_RULES_IN_PRIORITY_ORDER` (preview server flags), `EDIT_SCOPE_RULES_IN_PRIORITY_ORDER`, `WORDPRESS_TEMPLATE_RULES_IN_PRIORITY_ORDER`, `FRAMEWORK_CONFIG_RENDERING_RULES_IN_PRIORITY_ORDER`, `BLOCK_SHAPE_RULES_IN_PRIORITY_ORDER`, `CHARACTER_WIDTH_RULES_IN_PRIORITY_ORDER`, `RECIPE_KEY_RULES_IN_PRIORITY_ORDER`, `HOSTING_RULES_IN_PRIORITY_ORDER`, `ALT_QUALITY_RULES_IN_PRIORITY_ORDER`, `SITE_TYPE_RULES_IN_PRIORITY_ORDER`, `COMMIT_PRIORITY_RULES_IN_PRIORITY_ORDER`, `FILE_PRESENCE_STATE_RULES_IN_PRIORITY_ORDER`; decision tables as row tuples: `REJECT_ROWS` / `REVIEW_ROWS` (keyword accept/reject), `HARD_GATES`, the QA `CHECKLIST_ITEMS` |

Naming: classes `PascalCase`, functions / modules / folders `snake_case`, constants `UPPER_SNAKE` (PEP 8).
Deterministic code is a `*Collector` / `*Builder` / `*Writer` / `*Check`; only model-driven classes are called LLM-something.

To move an agent to a cheaper or stronger model, edit `shared/config/llm_model_settings.py`. To see which tools an agent gets, read
`shared/config/agent_tool_registry.py` (a test keeps it in sync with the code). Prompts are only in `shared/config/prompts/`.

More detail: [overview and capability map](docs/architecture/overview.md),
[execution flow](docs/architecture/execution-flow.md), [dependency rules](docs/architecture/dependency-rules.md),
[decisions](docs/decisions/).

## Install and run

```sh
uv sync                                   # or: pip install -e .
uv pip install -e '.[render]'             # optional: Playwright for rendered-DOM lenses
seo-agents https://github.com/<owner>/<repo> [--site-url https://example.com] [--render] [--build] [--llm-agents]

# Local checkout, no clone/PR:
python -m seo_agents.codebase_exploration /path/to/site [--site-url URL] [--render] [--build]
```

Requires Docker and `GITHUB_TOKEN` (classic PAT, `repo` scope) for the PR flow. Only
plain `https://github.com/<owner>/<repo>` URLs are accepted (anything else exits with code 2).
`--render`/`--build` (or `SEO_RENDER=1`/`SEO_BUILD=1`) provision node, Playwright
Chromium and Lighthouse in the sandbox on a best-effort basis; failures only reduce the
available lenses, and the reason is recorded.

Settings: `.env` holds only credentials (API keys, tokens, passwords, account ids; see `.env.example`). Every other
setting, from model names and base URLs to limits, worker counts, caches and switches, is a constant with its value in
[`src/seo_agents/utils/config.py`](src/seo_agents/utils/config.py), named like its environment variable. Change it
there for every run, or set an environment variable of the same name for one run (`SEO_MAX_PAGES=50 seo-agents ...`);
the host forwards such overrides into the sandbox.

Security: each run uses a fresh, uniquely named `--rm` container with CPU/memory/pid limits
and a fresh clone keyed by `owner/repo`; the analysed commit SHA is recorded and used as the
PR base. Clone + analysis run **without** `GITHUB_TOKEN`; only the PR phase gets it, and it
runs no repository code. `npm/yarn/pnpm install`, build and preview get an allowlisted
environment (no tokens or API keys), run as an unprivileged user in their own process
group, and are killed as a group on timeout. Secrets reach `docker exec` through a 0600
`--env-file`, never `-e KEY=VALUE`.

Each run pushes its own branch (`seo-agents/<date>-<sha7>`, no force-push). The PR commits
only the compact planner files (`seo_reports/exploration/manifest.json`, `summary.json`,
`performance_history.json`)
and on-page proposals within a 50 KB budget (`SEO_PR_COMMIT_BUDGET`; `SEO_PR_COMMIT_FULL=1`
commits everything), and puts the summary in the PR body.

## How exploration works

Deterministic code produces the facts; cheap models resolve only what code cannot. Works on
any stack: the rendered site (when available) is ground truth, framework adapters are seeds.

| Stage | What happens | Module |
| --- | --- | --- |
| A acquire | one snapshot (source dirs first; assets have their own budget; build output skipped; README/docs tagged `role: doc` and never treated as page content) → framework fingerprint (every framework above threshold, per package root for monorepos) → unified element index (JSX/TSX via tree-sitter; Vue/Svelte/Astro; HTML and every server template language; Markdown; JSON/YAML/TOML/PO data and i18n catalogs; composition edges). Every value has an exact span (`line, col, end_line, end_col`), content-anchored ids, same-file constant / prop / namespaced-i18n data flow, loop context (`in_loop`, `template_n`, `data_source` JSON pointers) and `shared`/`used_by` flags | `source_code_analysis/repository_snapshot/framework_detection.py`, `source_code_analysis/source_parsing/element_index/` (`element_index_builder.py`, `SourceFileParserFactory`) |
| B build/serve | `site_url`, else opt-in install+build+serve (per-tool port flags, yarn berry/corepack, workspace-root installs, readiness = 2xx), else pre-built HTML (flagged possibly stale), else source-only (degraded-mode banner in `manifest.json`). `SEO_INSTRUMENT=1` stamps `data-seo-src="file:line:col"` on rendered Vite/React elements for exact attribution | `live_site_measurement/site_build_and_serve/` (`SiteServingStrategyFactory`: deployed URL, prebuilt files, install + build + preview, source-only) |
| C URL manifest | adapters for every detected framework (file routes, router configs incl. route constants, pathname-switch SPAs, nav arrays, Next intercepting/parallel/`[locale]`, Remix v1, Gatsby `createPage`, Shopify, WordPress, Hugo/Jekyll/11ty front matter incl. TOML/aliases, Django/Laravel/Rails/Flask/Express/Razor) ∪ static params ∪ content collections ∪ sitemaps ∪ build output ∪ crawl ∪ gap-worker suggestions; every row has `discovered_by[]`; catch-all rewrites / client not-found views recorded as soft-404 risks | `source_code_analysis/route_discovery/framework_route_adapters/` (`route_adapter_registry.py`, `FrameworkRouteAdapterFactory`), `site_model/url_manifest.py`, `shared/config/framework_head_tag_recipes.py` |
| D measure | canonical host resolved first (apex→www, http→https chain), then per URL in parallel: raw HTML + headers, rendered DOM desktop+mobile (pooled Chromium), Lighthouse (parallel, partial runs kept), link status (`ok/broken/blocked/error`), served probes on the final host (robots/sitemap incl. `spa-shell-fallback`, soft 404, trailing slash on a real route, HSTS, X-Robots-Tag) | `live_site_measurement/*`, `site_model/site_model_workflow.py` (graph), `site_model/site_model_stages/` (`MeasurePageStage`, `CrawlDiscoveryStage`) |
| E attribute | served value → file:line:col: `data-seo-src` hint → lens agreement → exact literal → data/i18n → composed; links match href + anchor + DOM order; no `line:1` placeholders (unresolved → gap) | `site_model/source_lens/` (`SourceLens`), `site_model/value_attribution/` (`ServedValueAttributor` composing `AttributionCandidateFinder`, `AttributionDecider`, `LinkAttributor`) |
| F gap workers | typed small-model tasks with JSON-schema structured output, closed-set candidate ids, edit kind derived in code; transport retries separate from validation retries; small → haiku → mid only after 2 validation failures; caches keyed by repo + snapshot + code version | `llm_gap_resolution/` (`LlmGapResolver`), `shared/config/prompts/gap_workers/` |
| G assemble + verify | grounding validator (`verify: grounded/heuristic/failed` on every EDIT), scope pass (`scope: shell/layout/template/data/literal`, `shared_by`, `template_n`, per-route `head_scope`), coverage ledger reflecting failures, JSON Schema + referential-integrity validation | `site_model/site_model_builder.py` (entry), `site_model/site_model_stages/assemble_stage.py`, `site_model/site_model_assembly/`, `exploration_report_writers/` |

### Output: `seo_reports/exploration/` (sharded, the execution-stage contract)

`manifest.json` (snapshot, frameworks, hosting, canonical host, lenses, coverage, cost) and
`summary.json` (≤4k tokens, ranked `issues[]` with fact refs and fix target) are the planner
input. Workers load one shard: `site.json`, `entity.json`, `routes.json`, `pages/<route_id>.json`,
`images.json`, `links.json`, `metadata.json`, `structured_data.json`, `performance.json`,
`keywords.json`; `evidence/<ev_id>.json` is lazy. JSON Schemas live in `schemas/`. An EDIT is
applied only when `verify == "grounded"`; check `scope`/`shared_by` before editing a shared
file. Contract: [`docs/site-model.md`](docs/site-model.md). The older
`seo_reports/site_model/` files are still written for back-compat.

Accuracy is measured, not assumed: `scripts/score_fixtures.py` (hermetic: no model, no cache)
scores 19 golden fixture repos (`tests/fixtures/sites/`, incl. a pathname-switch SPA mirroring
the PR #8 portfolio, Remix, Gatsby, Eleventy, Express, Angular) for URL recall/precision,
head-field accuracy, heading/link/image precision+recall and edit-attribution accuracy.

```sh
PYTHONPATH=src .venv/bin/python scripts/score_fixtures.py --misses
```

## On-page SEO stage (`seo_agents.seo_optimization`)

Reads only the exploration JSON and writes proposals to `seo_reports/onpage/`. Client source is
never read or edited; a human reviews and applies the approved ones.

```sh
python -m seo_agents.seo_optimization path/to/seo_reports [--site-url https://www.example.com] [--publish]
```

Each page gets 4 model calls (intent + keyword map on small, one page plan on mid with a cached
system prompt and an explicit fact→slot assignment, alts + anchors on small, optional
E-E-A-T/AEO advice); everything else is deterministic (accessible names, image technical issues,
social tags, canonical, robots, viewport, redirects, sitemap/robots/llms.txt, FAQ↔JSON-LD,
dedup, JSON-LD `@id` graph). A **scope gate** blocks head changes that would land in a shared
shell or layout (e.g. a Vite SPA `index.html`) behind a site-level `chg_prerender` /
`chg_per_route_head`, retargeted to the framework's per-route head location (Next metadata,
Nuxt `useSeoMeta`, `<svelte:head>`, Remix `meta`, Astro layout props, Gatsby Head, front
matter, Liquid/WordPress/server templates).

Per page: `changes` (≤15 atomic ops: `set_text | set_attr | set_json | insert_node | remove |
platform_config`, one per template pointer, with `dedup_key`, `target.scope/shared_by`,
`depends_on`, `status`), `changes_more`, `advice`, `client_inputs` (also `client_inputs.json`).
Validators: grounding against served text + data JSON only (numbers incl. spelled-out), entity
repetition cap, no synonym swaps of the client's own terms, FAQ ∩ H2 = ∅, no repeated facts.
Settings: `SEO_ONPAGE_TIER`, `SEO_ONPAGE_ATTEMPTS`, `SEO_ONPAGE_ADVICE`,
`SEO_ONPAGE_REASONING_EFFORT`, `SEO_ONPAGE_CONCURRENCY`, `SEO_ONPAGE_MAX_PAGES`.

### Core Web Vitals and page speed (check 19 `performance`, docs/web-vitals.md)

Step 3 measures, step 5 judges. Lab data: Lighthouse 12/13 CLI (median of `SEO_LIGHTHOUSE_RUNS` per device) on one
representative page per template, or PageSpeed Insights; field data: the CrUX API (real-user p75, 28 days, per device)
for the public production URL (`CRUX_API_KEY`, `SEO_WEB_VITALS_FIELD_ORIGIN`), plus a browser probe on every rendered
page (LCP element, layout-shift sources, long animation frames, safe synthetic clicks). Findings state their data kind
(field-url / field-origin / lab / browser probe), list root causes (LCP phases and discovery, CLS culprits,
interaction phases), check budgets (`SEO_WEB_VITALS_BUDGETS`) and compare with the previous run through
`seo_reports/exploration/performance_history.json` (always committed), which is how an applied fix is validated.
INP comes only from field data. `SEO_LIGHTHOUSE` (`utils/config.py`, default `auto`): `0` skips Lighthouse, `npx` uses
`npx lighthouse`; an empty override (`SEO_LIGHTHOUSE=`) also turns it off.

### Competitor research and new articles (`seo_optimization/new_article_generation/`)

The only on-page step that reads the web (never the client source):

1. **competitors** (before the checks): for every page, fetch the pages that rank for its keywords (keyword
   research `competitor_urls` + live SERP top results via DataForSEO, or without DataForSEO a keyless web search of
   html.duckduckgo.com, robots-allowed, `SEO_CONTENT_SEARCH=0` turns it off). robots.txt is respected,
   HTML only, cached 7 days. Extract title, H1, H2/H3 outline, word count, lists/tables/images/video/FAQ, alt
   coverage, dates, JSON-LD. Find the shared patterns (depth, formats, common sub-topics, title and URL habits,
   freshness). `page_plan` gets them as `competitors` (structure only, never competitor text); `content_quality`
   flags depth and missing formats vs the median ranking page.
2. **articles** (after `site`): `ArticleGenerationPipeline` plans `SEO_ONPAGE_ARTICLES` (default 3) new blog articles from user
   demand (researched questions, content gaps, People Also Ask, competitor sub-topics, business seed topics), then for
   each: live SERP for its primary keyword -> competitor fetch + patterns + title inspiration + dated fact passages ->
   `article-writer` (mid) -> deterministic validator with repair loop -> fact check -> Markdown + JSON-LD.

Enforced on every article (`new_article_generation/article_rules.py`, `new_article_generation/article_writer.py`; numeric limits in
`content_validation/content_policy.py` `ARTICLE_LIMITS`):

| Area | Rule |
| --- | --- |
| Intent | primary keyword + questions come from the topic pool; every question gets its own H2/H3 (or FAQ) with a direct 40-70 word answer; answer-first intro |
| Depth | body ≥ 80% of the competitor median word count (floor clamped to 900-1800), 4-12 H2s, no 12-word phrase copied from a competitor (quoted / `<em>` titles exempt) |
| Title / H1 | title 30-60 chars with the primary keyword and a CTR hook (number, current year, brackets, question, colon benefit, power word) learned from ranking titles; no other year; differs from competitor titles |
| URL | `/<blog folder>/<slug>`: 2-6 lowercase hyphenated words, no repeated word, no folder word repeat, no year, no ids, names the topic, unique |
| Visuals | at least one table, one list, one Mermaid diagram and one image (client asset or `image_brief` to create) |
| Image SEO | unique descriptive alt (5-125 chars, 3+ words, no "image of" / file names / stuffing), descriptive image file names |
| Bullets | plain items (no typed markers), 2-10 per list, 1-40 words, consistent end punctuation, no duplicates; rendered as `- ` / `1. ` |
| Facts / freshness | every number is a small count, the run year, client content, or cited `[S#]` to a source dated within 2 years whose passage contains it (past years: any dated source); `Last updated` = run date; `fact_check` verdict + review-by date |
| Internal links / tags | ≥ 3 inline links to real site pages incl. the pillar; `link_from` = existing pages that should link to the article; 3-6 tags linked to `/blog/tags/<tag>`; `articles/index.json` `site_changes` proposes the tag pages, reverse links and blog-index entries |

Outputs: `onpage/competitors/index.json`, `onpage/articles/index.json`, `articles/<slug>.md` (ready-to-publish draft),
`articles/<slug>.json` (article data, `fact_check`, `json_ld`, research). Settings: `SEO_ONPAGE_ARTICLES` (0 = off),
`SEO_CONTENT_COMPETITORS` (pages per topic, default 5), `SEO_CONTENT_FETCH` (0 = no network),
`SEO_CONTENT_CACHE_DIR`, `SEO_CONTENT_CACHE_TTL_DAYS`, `SEO_ARTICLE_MAX_TOKENS`.

Apply step (explicit, after review): `python -m seo_agents.seo_optimization.new_article_generation.article_publisher seo_reports/onpage/articles
<app>` copies every `done` + fact-check `pass` article into a static-Markdown blog (`public/blog/<slug>.md`,
`<slug>.ld.json`, `blog.json` entry with `description`, `tags`, `linkFrom`) and draws an SVG illustration for any image
the app does not have yet. The app renders tag pages and "related articles" links from `blog.json`.

## Keyword research stage (`seo_agents.keyword_research`)

Runs between the exploration and the on-page stage. Reads only the exploration JSON, finds keywords per page with
real third-party data, judges each one, maps them site-wide and writes `seo_reports/keywords/`. The LLM proposes
keywords and hypotheses only; volumes, difficulty, SERP and trends come from providers, and Jev (TypeSafe) answers
atomic judgments that code turns into accept / reject / review.

```sh
python -m seo_agents.keyword_research path/to/seo_reports [--country US --location-code 2840 --language en] \
    [--competitor rival.com ...] [--pages ID|URL ...] [--max-iterations N] [--out DIR] [--site-url URL]
```

In the sandbox it always runs right after the exploration (orchestrator step 4) and commits `seo_reports/keywords/`
on the same PR; a failure is recorded and the run continues (`SEO_KEYWORD_*`, `DATAFORSEO_*`, `GOOGLE_ADS_*`, `GSC_*`, `TYPESAFE_*` are forwarded).

```
START -> load -> business_profile -> competitor_discovery -> research_loop -> map -> write -> END
                                                                  |
          per page, in parallel (SEO_KEYWORD_CONCURRENCY), a compiled LangGraph subgraph:
          START -> generate -> expand -> enrich -> judge --should_continue--> generate
                                                         \--> finish -> END   (quota met | max iterations | nothing new)
```

| Node | What happens |
| --- | --- |
| load | `PageBriefSelector` (reuses `ExplorationReportsLoader` + `PageContextBuilder`) -> one `PageBrief` per real page, own domain, market + targets, available providers |
| business_profile | generator profiles the business once (brand, offering, audience, competitors); `--competitor` domains merged in |
| competitor_discovery | seed queries (title, H1, exploration terms, seed topics) -> competitor URLs from the SERP -> **reverse research**: keywords each competitor URL ranks for; Search Console queries the page already gets; the most relevant are enriched up front |
| generate | needs = targets − accepted per slot; the generator gets the needs, competitor keywords + metrics, accepted keywords (this page and every other page, against cannibalization) and the rejected ones with their codes and reasons |
| expand | provider related keywords on last iteration's accepts (or the seeds) and questions (autocomplete / People-Also-Ask) while questions are needed; they join a per-page pool with the competitor/GSC keywords, and the most relevant fill the batch |
| enrich | volume, difficulty, CPC/bids, intent, SERP snapshot, GSC, content alignment; Google Trends compared in groups of 5 (direction, seasonality, regions) |
| judge | hard gates -> Jev judgments -> decision table -> composite score -> quota fill; a judge failure is `review` + `judge_error`, never a silent "no" |
| map | `KeywordToPageAssigner`: same keyword / token overlap / shared SERP URLs across pages -> `judge.same_intent`; the page with the best `composite_score × content_alignment` keeps it, the other gets `REJECT cannibalization` naming the winner; one primary per page; topic clusters (pillar = broadest primary head in a shared-token group) |
| write | `KeywordReportWriter` |

Targets per page (`contracts.ResearchTargets`): 1 primary, 4 secondary, 3 questions (AEO), 2 conversational (GEO),
0 short-tail for now (long tail first), max 4 iterations, 25 candidates per iteration.

**Data sources**: DataForSEO (volume, keyword difficulty, SERP + features + People-Also-Ask, related and
competitor-ranked keywords), Google Ads Keyword Planner (Ads volume, bids, ideas), Google Search Console (existing
impressions / position), Google Trends (interest over time, regions), autocomplete (questions). Every metric carries
provenance; a metric a provider did not return is unknown (an empty cell), never 0. With no provider configured the
stage still runs, flags a **DEGRADED** banner in the log and `summary.md`, and every keyword that needs data becomes
`review`. Without `TYPESAFE_API_KEY` the judge runs heuristic-only (gate-passing keywords become `review`). Without
`OPENROUTER_API_KEY` the stage refuses to run.

**Output** `seo_reports/keywords/`:

- `keyword_research.csv` — every candidate ever generated or expanded, one row each (accepted, rejected, review and
  `unevaluated` pool leftovers). Columns: `page_id, page_url, keyword, kind, tail, source, competitor_url, iteration,
  hypothesized_intent, judged_user_intent, serp_intent, journey_stage, search_volume, search_volume_ads,
  keyword_difficulty, cpc, bid_low, bid_high, ads_competition, ads_competition_level, provider_intent,
  trend_direction, seasonal_peak_months, top_regions, serp_features, people_also_ask, click_opportunity,
  serp_authority_share, gsc_impressions, gsc_position, content_alignment, factor_<name>…, composite_score, decision,
  final_status, mapped_page_url, rejection_codes, rejection_reasons, filter_stage (gate | jev | quota | mapping |
  not_evaluated), providers, retrieved_at, market, rationale`. Lists are `;`-joined; `rejection_reasons` explains how
  and why a keyword was not used.
- `keyword_map.json` — `{schema: "keyword-research/1", market, business, generated_at, filters, pages: {page_id:
  PageKeywordPlan}}`; each plan has `primary, secondary, questions, conversational, short_tail, intent,
  journey_stage, cluster {role, pillar_url, related_urls}, competitor_urls, content_gaps, iterations, status
  (complete | partial | failed)`.
- `pages/<page_id>.json` — brief, plan, competitor URLs, cannibalization moves and every record with full evidence
  and verdict (audit); `jev/` holds the logged Jev request payloads.
- `summary.json` / `summary.md` — counts per decision, rejection code and filter stage, complete vs partial pages,
  providers, Jev mode, generator failures, cost estimates when the components report them.

**How on-page uses it**: `keyword_map.json` is the keyword contract for `seo_agents.seo_optimization`: for page `page_id` it
should use `primary` for the title / H1 / description, work `secondary` into headings and copy, answer `questions` as
FAQ / direct answers (AEO), cover `conversational` prompts in the direct answer (GEO), match `intent` /
`journey_stage`, link cluster pages to `cluster.pillar_url` (and the pillar to `related_urls`), and treat
`content_gaps` as sections to consider. Pages with `status: partial` have fewer keywords than targeted;
`review` rows in the CSV need a human decision before they are used.

Settings: `SEO_KEYWORD_COUNTRY`, `SEO_KEYWORD_LOCATION_CODE`, `SEO_KEYWORD_LANGUAGE`, `SEO_KEYWORD_MAX_ITERATIONS`,
`SEO_KEYWORD_CONCURRENCY`, `SEO_KEYWORD_MAX_PAGES`, `SEO_KEYWORD_TIER`, `SEO_KEYWORD_REASONING_EFFORT`,
`SEO_KEYWORD_CACHE*`, `SEO_KEYWORD_AUTOCOMPLETE*`, `SEO_KEYWORD_ENRICH_SERP`, `SEO_KEYWORD_MAX_SPEND`,
`SEO_KEYWORD_COMPETITOR_*`, `SEO_KEYWORD_SAME_INTENT`, `KEYWORD_SITE_AUTHORITY` (values in `utils/config.py`).
Provider credentials (`DATAFORSEO_*`, `GOOGLE_ADS_*`, `GSC_*`, `TYPESAFE_API_KEY`) go in `.env`.

## Model tiers

`small` (`OPENROUTER_SMALL_MODEL`), `haiku` (`OPENROUTER_HAIKU_MODEL`), `mid`
(`OPENROUTER_MID_MODEL`), `large` (`OPENROUTER_LARGE_MODEL`, offline only with
`SEO_ALLOW_LARGE`). Skills choose a tier through `tier:` frontmatter; per-tier reasoning via
`OPENROUTER_<TIER>_REASONING_EFFORT` (escalations always reason at least `low`). Anthropic
models get `cache_control` on static system blocks; cost accounting uses provider cache
read/write multipliers.

## Repository context (`repo_context.json`)

The deterministic skill runners (`codebase_exploration_workflow.run_seo_signal_collectors()`, profiles in
[`shared/config/signal_profiles/profiles/`](src/seo_agents/shared/config/signal_profiles/profiles)) still write
`seo_reports/repo_context.json`: per-concern signals (sitemap/robots, canonicals/redirects,
rendering, client diagnostics, state, Core Web Vitals causes, security headers,
structured data, mobile, i18n, shareability, brand/entity, local business, AI-search
readiness) with precision labels, truncation flags and file references + content hashes
(no file copies by default). Its summaries also feed `site.json`.

## Legacy LLM category extractors (deprecated, opt-in: `--llm-agents` / `SEO_RUN_LLM_AGENTS=1`)

Deprecated: the site model covers this data more cheaply. A legacy-agent failure no longer
blocks publishing the site model or repo_context.

Each category has its own LangChain agent and packaged
[`SKILL.md`](src/seo_agents/shared/config/prompts/legacy_extractors): URLs, content, page
structure, internal links, metadata, media and E-E-A-T. The URL agent runs first;
its verified route/template catalog is shared with the other agents so all reports
cover the same pages. Each remaining agent has a fresh conversation, its own domain
skill and read-only listing, source-reading and search tools. Relevant earlier
reports, discovery notes and inspected paths are available on demand through
`query_prior_report` and `read_prior_report`. For example, content can look up the
link/media source IDs already extracted, metadata can inspect shared layouts and
headings, and E-E-A-T can consult copy and contact/policy links. Earlier notes are
leads to verify against source; using them is optional. No prior conversation or
extraction code is shared, and full reports are not inserted into prompts.

Agents run sequentially: URLs → page structure → internal links → media →
content → metadata → E-E-A-T. The terminal streams Docker output as it happens.
Each agent logs model rounds, completed source reads/searches, verification retries,
and a per-page report summary before the next agent starts. Long model calls emit
a waiting update every 15 seconds. Logs show task metadata and observation counts;
report payloads remain in memory until publication. Cross-report validation and
evidence assembly have their own progress messages. Failed runs keep the output
already streamed instead of printing the entire transcript again.

Content link/media references are checked against the earlier reports inside the
content agent's verification/repair loop, before metadata or E-E-A-T starts. Repair
feedback includes the failing JSON pointer, page and target report. After discovery
ends, a repair may spend up to two additional model rounds querying prior reports
and routes; broad source discovery stays closed. Unsupported references remain
explicit coverage gaps while the observed content is retained. The final cross-report
validation still checks all reports, including resumed results.

The workflow is:

1. Inventory the declared repository scope and capture a bounded in-memory
   source/asset snapshot. Record omissions and excluded subtrees; retain selected
   hidden framework configuration and generated Next.js route manifests.
2. Each agent reads configuration, entry points, templates, components and local
   data, then returns framework notes and a repository-specific Python script.
3. Check the script's Python syntax and allowed capabilities before execution.
4. Trial it in a separate worker with no credentials, imports, filesystem/network
   APIs or application execution. Enforce time, memory and output limits, then
   validate report fields, source locations, coverage and word counts.
5. Run the verified script again against the same snapshot; require identical
   output. Failed verification is returned to the agent for up to three attempts.
6. Validate route agreement and content-to-link/media references across reports,
   then send the seven in-memory reports to the existing JSON publisher.

Scripts, exploration notes, inspected paths and verification attempts are available
in graph state under `agent_runs`; JSON includes script/skill/snapshot hashes in
`extraction`. Client source, scripts and notes are not saved in this repository.
Rejected content observations identify the field's JSON pointer, actual type and
source location, with a repair hint. Every rejection is logged. Identical rejected
scripts reuse their validation error instead of being executed again. After three
failed attempts, `ExplorationIncomplete.checkpoint["agent_runs"][category]` retains
the last rejected script and repair errors; failed reports are never published.
Responses without the required `ExtractionPlan` are also returned for repair in
the existing conversation. Their finish reason and response type are retained in
run metrics; the script is null if the model never returned one.
Source relationships in `content_sources` use captured files and optional selectors
or JSON pointers. `pointer_validation` distinguishes resolved JSON pointers from
invalid pointers and unverified non-JSON selectors; unresolved relationships remain
coverage limitations. Observed content blocks still require valid file/line/source
IDs. Policy feedback lists multiple violations together, including source lines,
and nested pure helpers are checked and executed using the same capability rules.
Source capture is capped at 2,000 loaded files, 500 KB per file and 20 MB total;
inventory continues after capture limits. Omissions/truncation and unreadable files
are reported individually. A file listed or accessed is not a file understood.
Source-backed extraction
can adapt to different frameworks, but verification does not prove semantic
completeness or rendered-browser equivalence. Runtime API/CMS data and unsupported
framework semantics must remain explicit gaps. Linux workers enforce a 512 MiB
address-space limit; macOS local workers periodically check resident memory.

Set `OPENROUTER_API_KEY` in `.env` and a tool-calling `OPENROUTER_MODEL` in `utils/config.py`. Agent
mode is the default (`SEO_EXPLORATION_MODE=agent`) and fails explicitly if the model
is disabled or extraction cannot be verified. To use the previous deterministic
React/Next.js extractor offline, set `SEO_EXPLORATION_MODE=static` (or pass
`mode="static"` to `run_llm_category_extraction`). `SEO_NO_LLM=1` alone does not select static
mode. No model key is required for static mode or JSON-only analysis.

Model responses use a combined reasoning/output cap of 32,768 tokens by default
(`OPENROUTER_MAX_TOKENS`). `utils/config.py` sets `OPENROUTER_REASONING_EFFORT = 'none'`
so the default Flash model leaves room for the structured extractor (a weak effort is never applied to the mid /
large tiers or an escalation). Change it to `low`, `medium`, another supported effort, or `default` to omit the
override (an empty override lets the Flash and small tiers use `none` and other models their provider's default).
Overrides are forwarded into Docker and these values are included in resume identity. A `length` finish reason
is reported with token usage when available; it does not become a valid report.
`SEO_MAX_DISCOVERY_ROUNDS` defaults to 12 model rounds with repository tools per
category. After that, the final structured-response tool remains available and
repository tools are removed. Budget exhaustion is recorded in run metrics,
report extraction metadata and page coverage limitations; it is not complete
semantic exploration. The generated script still receives the full captured
source snapshot. This setting is configurable (1–100) and invalidates resume reuse.

## Corpus evidence and read-only exploration

`run_llm_category_extraction` also returns `state["evidence"]`, a separate version 1.0 bundle.
It contains the seven reports, complete **captured** textual source corpus, asset
inventory, file roles/capture states, cached AST import/data-source candidates,
local JSON values with JSON pointers, Markdown references, literal HTML evidence,
raw JSON-LD and syntax errors, source sitemaps/robots, page/source relationships,
link occurrences and destination inventory, exact content fingerprints, and lexical
term counts separated from declared keywords. These are source observations and
qualified derived views. There are no invented search-volume or ranking metrics.
Generic index candidates are not automatically treated as public page content.

`source_relationships` provides a reverse lookup by relative source path: directly
observed page IDs, pages connected only by candidate import dependencies, capture
status, candidate file roles, and a JSON pointer to the captured source. Files
without a page association remain explicit; this does not prove they are unused.
`coverage.source_attribution` counts these states and identifies report-referenced
files outside the captured corpus. This is especially relevant in legacy static
mode, whose filesystem extractor can inspect files beyond the snapshot budgets.

The literal HTML index also preserves headings, navigation-link occurrences and
media attributes, including anchor text, image alternatives and semantic sections.
Canonical/hreflang annotations remain distinct from navigational links. Agents can
query these facts without reparsing a file for each field.

The bundle retains full captured source so unsupported or omitted semantic
extraction has a recovery path. It cannot contain unavailable CMS/API records,
unreadable files or content beyond declared capture limits. Those are explicit
gaps. It does not claim every possible URL or every rendered state was discovered.

Agents receive a compact summary, then use role-filtered inventories, batched
reads/searches and paginated context queries. Tool responses are limited to 16 KB
with recovery cursors, including within long/minified lines. Per-agent metrics
record tool calls, returned bytes, repeated reads, model response counts and
provider token usage when available; unavailable token counts remain null.
Static mode composes/parses pages once for all seven reports.

Explore without cloning, committing or publishing; JSON goes to stdout and logs
to stderr. Choose an artifact location outside this agent checkout:

```sh
python -m seo_agents.codebase_exploration.deprecated_llm_category_extractors.evidence_bundle.inspect_evidence_cli /path/to/site --mode agent > /tmp/exploration.json
# Offline legacy extraction plus the same corpus/evidence views:
python -m seo_agents.codebase_exploration.deprecated_llm_category_extractors.evidence_bundle.inspect_evidence_cli /path/to/site --mode static > /tmp/exploration.json
# Query the saved evidence without source, models or network access:
python -m seo_agents.codebase_exploration.deprecated_llm_category_extractors.evidence_bundle.inspect_evidence_cli /tmp/exploration.json --query /pages
python -m seo_agents.codebase_exploration.deprecated_llm_category_extractors.evidence_bundle.inspect_evidence_cli /tmp/exploration.json --query /reports/content/pages/0
# Recover source/page relationships for src/layout.tsx (JSON-pointer escaping):
python -m seo_agents.codebase_exploration.deprecated_llm_category_extractors.evidence_bundle.inspect_evidence_cli /tmp/exploration.json --query /source_relationships/src~1layout.tsx
```

`query_evidence(bundle, pointer, offset=...)` supports JSON-pointer queries. List
results contain previews and item pointers. Larger values return JSON text chunks
with character offsets. Full content remains in the bundle; previews are not the
artifact. Source paths in pointers escape `/` as `~1` and `~` as `~0`.

## Runtime observations and speed coverage

Without a runtime URL, every enumerated eligible concrete URL has a pending HTTP
baseline record. Dynamic families remain unresolved with an unknown instance
denominator. Concrete dynamic instances may use optional `route_family` and
`instance_status="concrete"` page context; unknown instances are never invented.
Optional page fields also include `locale` and `content_sources`.

An explicit runtime URL enables serial initial-response observations:

```sh
python -m seo_agents.codebase_exploration.deprecated_llm_category_extractors.evidence_bundle.inspect_evidence_cli /path/to/site --mode static \
  --site-url https://example.com --max-runtime-pages 100 --runtime-timeout 12 \
  > /tmp/exploration.json
```

Routes should already contain their public base paths. The configured origin
defines internal scope; domain substrings are not used. Meaningful query variants,
path case and raw link occurrences are preserved. Fragments share a fetch, and
source `<base>` declarations are considered for source-link resolution. Local
sitemap URLs join the frontier when they match the configured origin. External
destinations and remote child sitemaps are not crawled; no recursive crawl is added.

Each eligible concrete URL is attempted once within the request budget or remains
pending. Results distinguish success, timeout, failure, access blocks, non-HTML,
HTTP errors and redirect outcomes. Fresh isolated workers enforce a per-URL wall
timeout and do not inherit credentials/cookies. Responses retain selected headers,
redirect chains, initial HTML (512 KB cap) and parsed initial-response evidence,
separate from source declarations. Metrics are request-to-header/first-body-byte
and bounded body-read timings, not browser load times or Web Vitals. No LCP, CLS,
FCP, TBT, INP, Lighthouse score, field data or device emulation is fabricated.
Build mode/deployment identity and origin/CDN caches remain unverified.

Initial-response records retain text boundaries, headings, metadata, media and
JSON-LD independently of the source reports. `runtime.link_occurrences` and
`runtime.destinations` preserve response links resolved against the final URL and
first `<base href>`. New internal destinations appear in
`coverage.initial_response_extraction.new_internal_destinations_not_scheduled`;
they are outside the measured source frontier, and are not silently fetched.
`runtime.source_comparisons` compares source title declaration sets with observed
initial-response title sets. Inherited defaults may explain differences; these
comparisons are review evidence, not proof of a defect. Partial bodies, HTTP
errors, missing source rows or missing titles produce `not-comparable` states.

## Resume and invalidation

Completed category results can be reused with `--resume /tmp/previous.json` on an
unchanged capture, mode, extraction code/skills, dependency versions and model
selection. Runtime observations are always refreshed. Partial source captures
cannot be reused conservatively. Shared-source changes invalidate the whole source
result instead of attempting dependency-aware incremental invalidation.

```sh
python -m seo_agents.codebase_exploration.deprecated_llm_category_extractors.evidence_bundle.inspect_evidence_cli /path/to/site --mode static \
  --resume /tmp/exploration.json > /tmp/exploration-resumed.json
```

Python callers may pass `on_checkpoint(state)` to retain each completed step.
`ExplorationIncomplete.checkpoint` exposes completed work after failures or handled
interruptions. The CLI emits a partial bundle and exits with status 2 after these
failures. It does not automatically write checkpoints or survive a hard process
kill; a caller must persist callbacks if that behavior is needed.

The existing GitHub publisher still consumes only the seven category reports.
The richer source bundle is returned/exported explicitly; it is not added to PRs.
The existing `seo-agents` command retains its GitHub pipeline behavior.

## Report contract

Every report contains `schema_version`, `category`, `extraction`, and `pages`.
Each page carries its route, template, dynamic-route flag and extraction coverage.
Source evidence includes `file`, `line`, and `source_id` so agents can join content
references with links and media. No machine-specific checkout paths are saved.

| File | Contents |
| --- | --- |
| `content.json` | Full observed literal text fragments, UI labels, word counts, link/media references |
| `page_structure.json` | Heading text and levels, semantic landmarks |
| `internal_links.json` | Page-specific anchor text, original href, normalized destination, rel and target |
| `metadata.json` | HTML metadata values and literal Next.js title/description declarations, including layouts |
| `media.json` | Sources, alt, responsive attributes, declared dimensions, local source bytes, readable intrinsic dimensions, priority/preload and loading behavior |
| `urls.json` | Route templates, dynamic patterns, depth and query links |
| `eeat.json` | Visible candidate evidence for authorship, experience, expertise, trust, reviews and dates, policy links and possible citations |

Artifacts contain observations rather than embedded LLM judgments. The category
contract is validated both during extraction and before the PR publishes files.
Internal relative paths remain intact in `href`; `target_url` resolves them against
the page route. Absolute links are preserved without guessing the production origin.

## Legacy static mode coverage and media measurements

The legacy extractor follows Vite module-script mount entries before examining the React
app. Tree-sitter parses JavaScript/JSX and TypeScript/TSX without executing them.
Supported semantics include same-file/imported components, props and children,
JSON-backed maps and destructuring, literal pathname dispatch, basic React Router
routes, template strings and allowlisted pure data transformations. Local public-file
fetches are resolved without network requests. Object-valued click selections produce
separately labelled interaction states rather than being mixed into initial content.

The Next.js file-route fallback still inventories layouts and literal declarations;
its runtime props and data remain unresolved. Arbitrary router configurations,
unsupported expressions, browser-only state, API/CMS responses and CSS visibility
remain explicit gaps. A module entry that cannot resolve its root component fails
rather than publishing an empty HTML-shell-only report. Complete browser coverage
is not claimed.

Content fragments carry section IDs/headings, source locations, composition instance
IDs and JSON-pointer provenance. Content sections are listed separately for agents
to reconstruct hierarchy. Resource links such as the resume PDF are distinguished
from internal page links. E-E-A-T candidates use visible section context; they do not
verify credentials, employment, firsthand experience or reputation.

Media bytes describe local source assets, not optimized transfer bytes. PNG, GIF,
JPEG, WebP and SVG dimensions are read when supported. If `ffprobe` is installed,
local video dimensions and duration are measured with a timeout and network protocols
disabled. Otherwise these measurements remain unknown. Remote covers retain unknown
bytes/dimensions. `media.json` also contains a local asset manifest, including assets
not found in page-media records, so a favicon or unused asset is not silently lost.
A 200 KiB image-source budget is a review heuristic. Image undersizing requires its
display size. Declared loading and supported framework defaults are recorded.

## In-memory workflow

Analysis reads the target checkout and returns Python dictionaries in graph state.
Agent mode also retains its source snapshot and verified scripts in that state.
Reports and findings are not saved in this agent repository. No client snapshots,
audit files or generated artifacts are retained here. Docker transfers and video
probe output are streamed through memory.

After analysis completes, the PR publisher validates and serializes the in-memory
reports, then writes the seven JSON files into the target checkout inside the
sandbox for the PR commit. No report files are reloaded from local output folders.
A complete report payload is required before publication starts. Synthetic tests
use temporary directories outside this codebase and keep generated reports in memory.

## Local checks

```sh
uv run pytest -q
PYTHONPATH=src python scripts/benchmark_exploration.py
```

See [the implementation review](docs/exploration-improvements.md) for the
current-state map, suggestion decisions, benchmark evidence and remaining gaps.
