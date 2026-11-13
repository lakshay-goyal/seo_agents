# Execution flow

How one `seo-agents https://github.com/<owner>/<repo>` run travels through the code. Paths are relative to
`src/seo_agents/`.

## 1. Host side

```mermaid
sequenceDiagram
    participant U as User
    participant M as main.py
    participant P as docker_sandbox/host_side_sandbox_runner.py<br/>HostSideSandboxRunner
    participant C as Docker container
    U->>M: seo-agents <github_url> [--site-url] [--render] [--build] [--llm-agents]
    M->>M: GitHubVerifier (exit 2 if invalid), EnvironmentVerifier: require GITHUB_TOKEN
    M->>M: forward_env(): copy allowed env vars (OPENROUTER_*, SEO_*, DATAFORSEO_*, LANGFUSE_*, ...), pick SEO_RUN_ID
    M->>P: CommandRunnerFactory().create('docker') -> DockerContainerCommandRunner; HostSideSandboxRunner().run(...)
    P->>C: provision once (container_runtime_provisioner.py): pip install pyproject deps, create seo-build user
    P->>C: (--render/--build) node, Playwright Chromium, Lighthouse (best effort)
    P->>C: copy src/ (.py .md .json) to /opt/seo_agents/src
    P->>C: python3 container_phase_entrypoint.py analyze <url> [site_url]  (env WITHOUT GITHUB_TOKEN)
    C-->>P: prints SEO_BUNDLE=<path>
    P->>C: python3 container_phase_entrypoint.py publish <url> <bundle>  (env = token + PR settings only)
    C-->>P: prints SEO_PR_URL=<url>
    P->>C: tar /tmp/seo_agent_runs/<run id> (in a finally: also after a failed run)
    C-->>P: run folder -> ./seo_agent_runs/<run id>/ on the host (ContainerRunFolderCollector)
    P-->>M: PR URL
```

Both phases run inside `AgentRunObservability.observed_run(...)` with the run id the host chose, so they append to
the same `agent_run_log.jsonl` (and, in `analyze`, mirror to the same Langfuse trace). `publish` gets the run-log
settings but no Langfuse keys. A `localhost` Langfuse URL is rewritten to `host.docker.internal` for the container.

The two `docker exec` phases are the security boundary: repository code (install/build) only runs in
`analyze`, which never sees the GitHub token; `publish` has the token but runs no repository code.

## 2. Container `analyze` phase: `seo_pipeline/seo_pipeline_orchestrator.py`

`docker_sandbox/container_phase_entrypoint.py analyze` calls `run_pipeline()`, which builds a `SeoPipelineOrchestrator`: a
straight-line LangGraph over `SeoPipelineState` (`seo_pipeline/seo_pipeline_state.py`). Each step method asks
`SeoStageWorkflowFactory` (`seo_pipeline/seo_stage_workflow_factory.py`) for the one object it runs:

```mermaid
flowchart LR
    S((START)) --> clone["1 clone<br/>GitRepositoryCloner"]
    clone --> install["2 install<br/>RepositoryDependencyInstaller<br/>(only --build, no --site-url)"]
    install --> explore["3 explore<br/>CodebaseExplorationWorkflow"]
    explore --> kw["4 keywords<br/>KeywordResearchWorkflow"]
    kw --> op["5 optimize (on-page + technical)<br/>SeoOptimizationWorkflow"]
    op --> off["6 off-page<br/>OffPageSeoWorkflow"]
    off --> bundle["7 bundle<br/>ReportBundleWriter"]
    bundle --> evaluate["8 evaluate<br/>AgentEvaluationWorkflow"]
    evaluate --> E((END))
```

Steps 1-3 and 7 must succeed. Steps 4, 5, 6 and 8 catch exceptions, record them in `state.errors`, and the run continues
so the exploration reports are still published. Every step runs inside `logged_pipeline_step(...)`, which opens a
`pipeline_step` span in the run log around it. Off-page runs after on-page: it works on other people's websites
(prospects, publishers, live links), reads the keyword business profile, and keeps its own ledger. Keyword research runs before on-page because the on-page
`keyword_plan` check (`KeywordPlacementCheck`) reads `seo_reports/keywords/keyword_map.json`.

## 3. Each workflow's LangGraph nodes

### Step 3: `codebase_exploration/codebase_exploration_workflow.py` (`CodebaseExplorationWorkflow`)

```
capture_snapshot -> 17 SEO signal collectors from SeoSignalCollectorFactory (code_exploration ... ai_search_readiness)
  -> write_repo_context -> build_site_model -> run_deprecated_llm_category_extractors (opt-in) -> finish
```

`build_site_model` runs its own map-reduce graph (`codebase_exploration/site_model/site_model_workflow.py`; one class
per stage in `site_model/site_model_stages/`; `SiteModelWorkflow` declares every node and edge):
acquire -> build_serve -> url_manifest -> measure_page (one `Send` per URL, crawl waves) -> attribute ->
gap_worker (one `Send` per task, `LlmGapResolver`, the only model calls) -> assemble. The collectors never call a model.
The collectors' results reach the site model as `ExplorationSignals` (`shared/exploration_contract/exploration_signals.py`):
`acquire` starts from the route collector's routes (it discovers routes itself only when none were handed over, e.g.
`explore_site` run on its own) and `assemble` summarises the signals into site.json `deterministic_signals`, which the
later stages read back through `SiteSignalSummary`. Every page value is written as a field record
(`shared/exploration_contract/page_field_record.py`). Details: `codebase_exploration/README.md`.

### Step 4: `keyword_research/keyword_research_workflow.py` (`KeywordResearchWorkflow`)

```
load -> business_profile -> competitor_discovery -> research_loop -> map -> write
research_loop: pages in parallel, each runs a compiled subgraph:
  generate -> expand -> enrich -> judge --should_continue--> generate | finish
```

`load` uses `PageBriefSelector` (`page_brief_selector.py`, built on `exploration_report_reader`). `generate` calls the LLM generator,
`expand`/`enrich` call the `ResearchToolkit` (`KeywordDataAggregator` over the provider clients), `judge` calls the Jev-backed `KeywordJudge`.
`build_graph()` and `build_page_loop()` of `KeywordResearchWorkflow` wire both graphs: each node name next to the node
and the collaborators it receives. Nodes with their own logic are one class per module in
`keyword_research/keyword_research_nodes/` (`LoadPageBriefsNode`, `BusinessProfileNode`, `CompetitorDiscoveryNode`,
`ResearchLoopNode`; page loop `GenerateKeywordCandidatesNode`, `ExpandKeywordCandidatesNode`, `EnrichKeywordMetricsNode`,
`JudgeKeywordCandidatesNode`, `FinishPageLoopNode`) and receive `KeywordResearchComponents` (lazy toolkit / generator /
judge), not the workflow. `map` and `write` are workflow methods: `map_keywords_to_pages()` runs `KeywordToPageAssigner`
(`CannibalizationResolver`, `PrimaryKeywordSelector`, `PageKeywordPlanBuilder`), `write_keyword_reports()` runs
`KeywordReportWriter`.

### Step 5: `seo_optimization/seo_optimization_workflow.py` (`SeoOptimizationWorkflow`)

```
load -> competitors -> 21 checks in SeoCheckFactory CHECK_RUN_ORDER (10 on-page, 9 technical, fact_check, qa) -> site -> articles -> write
```

The nodes are built in graph order by `SeoOptimizationNodeFactory` (same module) from the collaborators the workflow
constructor received.

- `load`: `ExplorationReportsLoader` + `PageContextBuilder` (`exploration_report_reader/`), one context per selected page (`SEO_ONPAGE_MAX_PAGES`).
- `competitors`: `CompetitorResearch` fetches pages ranking for each page's keywords.
- each check is a `SeoCheckNode`: runs the check for every page in a thread pool (`SEO_ONPAGE_CONCURRENCY`);
  a page whose `depends_on` checks did not finish is `skipped`; an exception marks only that page/check `failed`.
- `qa`: `QaConsolidationCheck` dedups across all checks. `site`: `SiteWideChangeBuilder`.
- `articles`: `ArticleGenerationPipeline` (`SEO_ONPAGE_ARTICLES`, 0 = off). `write`: `OnpageReportWriter` -> `seo_reports/onpage/`.

### Step 6: `off_page_seo/off_page_seo_workflow.py` (`OffPageSeoWorkflow`)

```
load -> competitors -> discover (9 strategies) -> deduplicate -> evaluate -> prioritize -> outreach -> ledger -> monitor -> measure -> write
```

Each node is one step method of `OffPageSeoWorkflow` (`load_target_site` ... `write_reports`), paired with its node name
in `steps_in_graph_order()`; components (page client, search, backlink provider, Hunter, GSC, GA4, model writer,
settings) are injected or built by `OffPageComponentFactory`. Output: `seo_reports/offpage/`
(including `ledger.json`). Nothing is sent: approval and sending are CLI subcommands. Details:
[`off_page_seo/README.md`](../../src/seo_agents/off_page_seo/README.md).

### Step 7: bundle

`report_publishing/report_bundle_writer.py` (`ReportBundleWriter`) collects the report files into one bundle JSON and prints its path as `SEO_BUNDLE=`.

### Step 8: evaluate

`agent_evaluation/agent_evaluation_workflow.py` (`AgentEvaluationWorkflow`) evaluates the run that just happened:

```
load (AgentRunRecordLoader: run log + seo_reports/ + pipeline state -> AgentRunRecord)
  -> evaluate (EvaluatorFactory + EvaluationRunner: log evaluators, report evaluators, LLM-judge evaluators)
  -> advise (AgentPerformanceAdvisor) -> write (<run folder>/evaluation/evaluation_report.{json,md})
  -> publish scores (LangfuseScorePublisher)
```

It runs after the bundle so the evaluation report is not part of the pull request. `SEO_EVALS=0` skips it,
`SEO_EVAL_LLM_JUDGE=0` keeps only the deterministic evaluators, and with `SEO_OBSERVABILITY=0` there is no run log
and the step says so. Details: [observability-and-evals.md](../observability-and-evals.md).

## 4. Container `publish` phase

`container_phase_entrypoint.open_reports_pull_request()` reads the bundle, checks it belongs to the same repository, and calls
`report_publishing/github_pull_request_publisher.GitHubPullRequestPublisher.create()` (commit selection in
`commit_budget_planner.py`, PR text in `pull_request_body_renderer.py`): new branch `seo-agents/<date>-<sha7>`, commit within the
`SEO_PR_COMMIT_BUDGET`, push, open the PR, print `SEO_PR_URL=`.

## 5. Running one stage alone (no Docker, no clone)

Each stage has a `__main__` and reads or writes plain folders, so you can run it against a local checkout:

```sh
# step 3: explore a local checkout -> <path>/seo_reports/
python -m seo_agents.codebase_exploration /path/to/site [--site-url URL] [--render] [--build] \
    [--with-llm-agents] [--no-site-model] [-o repo_context.json] [--site-model-dir DIR] [--content none|referenced|all]

# step 4: keyword research from existing reports -> seo_reports/keywords/
python -m seo_agents.keyword_research /path/to/site/seo_reports [--country US] [--location-code 2840] \
    [--language en] [--competitor rival.com ...] [--pages ID|URL ...] [--max-iterations N] [--out DIR] [--site-url URL]

# step 5: on-page + technical proposals -> seo_reports/onpage/
python -m seo_agents.seo_optimization /path/to/site/seo_reports [--site-url URL] [--pages ID|URL ...] \
    [--run-date YYYY-MM-DD] [--out DIR] [--publish]

# step 6: off-page opportunities, drafts, ledger -> seo_reports/offpage/ (then human actions on the ledger)
python -m seo_agents.off_page_seo run /path/to/site/seo_reports [--site-url URL] [--competitor rival.com ...] [--strategies a,b]
python -m seo_agents.off_page_seo monitor /path/to/site/seo_reports
python -m seo_agents.off_page_seo approve <id> --by NAME ; python -m seo_agents.off_page_seo send <id> --confirm

# step 8: evaluate a finished run again (any time later) -> <run folder>/evaluation/
python -m seo_agents.agent_evaluation seo_agent_runs/<run id> [--reports-dir DIR] [--no-llm-judge] [--only NAME,NAME] \
    [--fail-on-failed]
python -m seo_agents.agent_evaluation --list
```

The stage commands (steps 3-6) log their run the same way the pipeline does: they print the run folder
(`<system temp dir>/seo_agent_runs/<run id>/` unless `SEO_RUN_LOG_DIR` is set) when they finish, and that folder can
be given to `seo_agents.agent_evaluation`.

Requirements: `keyword_research` and `seo_optimization` exit if `OPENROUTER_API_KEY` is unset. `off_page_seo` needs no
key at all (keyless search + robots-aware page fetches; templates instead of model drafts). Provider keys
(`DATAFORSEO_*`, `GOOGLE_ADS_*`, `GSC_*`) and `TYPESAFE_API_KEY` are optional; without them keyword research runs
degraded and data-dependent keywords become `review`. `seo_optimization --publish` commits `seo_reports/onpage/` and pushes the
current branch (`seo_optimization/optimization_report_output/onpage_reports_git_publisher.py`).

The whole container pipeline can also run in one local process:
`python src/seo_agents/docker_sandbox/container_phase_entrypoint.py <github_url> [site_url]` (both phases; needs `GITHUB_TOKEN`).
