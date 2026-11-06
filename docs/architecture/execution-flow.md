# Execution flow

How one `seo-agents https://github.com/<owner>/<repo>` run travels through the code. Paths are relative to
`src/seo_agents/`.

## 1. Host side

```mermaid
sequenceDiagram
    participant U as User
    participant M as main.py
    participant P as sandbox/host_pipeline.py<br/>SandboxPipeline
    participant C as Docker container
    U->>M: seo-agents <github_url> [--site-url] [--render] [--build] [--llm-agents]
    M->>M: GitHubVerifier (exit 2 if invalid), EnvironmentVerifier: require GITHUB_TOKEN
    M->>M: forward_env(): copy allowed env vars (OPENROUTER_*, SEO_*, DATAFORSEO_*, ...)
    M->>P: create_sandbox() -> DockerSandbox; SandboxPipeline().run(...)
    P->>C: provision once: pip install pyproject deps, create seo-build user
    P->>C: (--render/--build) node, Playwright Chromium, Lighthouse (best effort)
    P->>C: copy src/ (.py .md .json) to /opt/seo_agents/src
    P->>C: python3 container_entrypoint.py analyze <url> [site_url]  (env WITHOUT GITHUB_TOKEN)
    C-->>P: prints SEO_BUNDLE=<path>
    P->>C: python3 container_entrypoint.py publish <url> <bundle>  (env = token + PR settings only)
    C-->>P: prints SEO_PR_URL=<url>
    P-->>M: PR URL
```

The two `docker exec` phases are the security boundary: repository code (install/build) only runs in
`analyze`, which never sees the GitHub token; `publish` has the token but runs no repository code.

## 2. Container `analyze` phase: `orchestrator.py`

`sandbox/container_entrypoint.py analyze` calls `orchestrator.run_pipeline()`, a straight-line LangGraph over
`PipelineState`:

```mermaid
flowchart LR
    S((START)) --> clone["1 clone<br/>RepositoryCloner"]
    clone --> install["2 install<br/>SiteServer.install<br/>(only --build, no --site-url)"]
    install --> explore["3 explore<br/>RepoAnalysisWorkflow"]
    explore --> kw["4 keywords<br/>KeywordResearchWorkflow"]
    kw --> op["5 onpage<br/>OnpageAnalysisWorkflow"]
    op --> bundle["6 bundle<br/>report_bundle.write_bundle"]
    bundle --> E((END))
```

Steps 1-3 and 6 must succeed. Steps 4 and 5 catch exceptions, record them in `state.errors`, and the run continues
so the exploration reports are still published. Keyword research runs before on-page because the on-page
`keyword_plan` check reads `seo_reports/keywords/keyword_map.json`.

## 3. Each workflow's LangGraph nodes

### Step 3: `repo_analysis/repo_analysis.py` (`RepoAnalysisWorkflow`)

```
capture_snapshot -> 17 deterministic agents (code_exploration ... ai_search_readiness)
  -> write_repo_context -> build_site_model -> run_legacy_llm_extractors (opt-in) -> finish
```

`build_site_model` runs its own map-reduce graph (`repo_analysis/site_model/site_model_workflow.py`):
acquire -> build_serve -> url_manifest -> measure_page (one `Send` per URL, crawl waves) -> attribute ->
gap_worker (one `Send` per task, the only model calls) -> assemble. The deterministic agents never call a model.
Details: `repo_analysis/README.md`.

### Step 4: `keyword_research/keyword_research.py` (`KeywordResearchWorkflow`)

```
load -> business_profile -> competitor_discovery -> research_loop -> map -> write
research_loop: pages in parallel, each runs a compiled subgraph:
  generate -> expand -> enrich -> judge --should_continue--> generate | finish
```

`load` uses `page_selection.PageSelector` (built on `site_reports`). `generate` calls the LLM generator,
`expand`/`enrich` call the `ResearchToolkit` (providers), `judge` calls the Jev-backed `KeywordJudge`.

### Step 5: `onpage/onpage_analysis.py` (`OnpageAnalysisWorkflow`)

```
load -> competitors -> 20 checks in CHECKS order -> qa -> site -> articles -> write
```

- `load`: `site_reports` loader + `PageContextBuilder`, one context per selected page (`SEO_ONPAGE_MAX_PAGES`).
- `competitors`: `CompetitorResearch` fetches pages ranking for each page's keywords.
- each check is a `CheckNode`: runs the check for every page in a thread pool (`SEO_ONPAGE_CONCURRENCY`);
  a page whose `depends_on` checks did not finish is `skipped`; an exception marks only that page/check `failed`.
- `qa`: `QaConsolidationCheck` dedups across all checks. `site`: `SiteLevelBuilder`.
- `articles`: `ArticleStudio` (`SEO_ONPAGE_ARTICLES`, 0 = off). `write`: `OnpageOutputWriter` -> `seo_reports/onpage/`.

### Step 6: bundle

`sandbox/report_bundle.py` collects the report files into one bundle JSON and prints its path as `SEO_BUNDLE=`.

## 4. Container `publish` phase

`container_entrypoint.publish()` reads the bundle, checks it belongs to the same repository, and calls
`sandbox/git/pull_request.PullRequestPublisher.create()`: new branch `seo-agents/<date>-<sha7>`, commit within the
`SEO_PR_COMMIT_BUDGET`, push, open the PR, print `SEO_PR_URL=`.

## 5. Running one stage alone (no Docker, no clone)

Each stage has a `__main__` and reads or writes plain folders, so you can run it against a local checkout:

```sh
# step 3: explore a local checkout -> <path>/seo_reports/
python -m seo_agents.repo_analysis /path/to/site [--site-url URL] [--render] [--build] \
    [--with-llm-agents] [--no-site-model] [-o repo_context.json] [--site-model-dir DIR] [--content none|referenced|all]

# step 4: keyword research from existing reports -> seo_reports/keywords/
python -m seo_agents.keyword_research /path/to/site/seo_reports [--country US] [--location-code 2840] \
    [--language en] [--competitor rival.com ...] [--pages ID|URL ...] [--max-iterations N] [--out DIR] [--site-url URL]

# step 5: on-page + technical proposals -> seo_reports/onpage/
python -m seo_agents.onpage /path/to/site/seo_reports [--site-url URL] [--pages ID|URL ...] \
    [--run-date YYYY-MM-DD] [--out DIR] [--publish]
```

Requirements: `keyword_research` and `onpage` exit if `OPENROUTER_API_KEY` is unset. Provider keys
(`DATAFORSEO_*`, `GOOGLE_ADS_*`, `GSC_*`) and `TYPESAFE_API_KEY` are optional; without them keyword research runs
degraded and data-dependent keywords become `review`. `onpage --publish` commits `seo_reports/onpage/` and pushes the
current branch (`onpage/output/pr_publisher.py`).

The whole container pipeline can also run in one local process:
`python src/seo_agents/sandbox/container_entrypoint.py <github_url> [site_url]` (both phases; needs `GITHUB_TOKEN`).
