# `codebase_exploration`: pipeline step 3, read the client's code and write SEO evidence

## What this stage does

The pipeline has already cloned the client repository (step 1) and, with `--build`, installed its dependencies
(step 2). This stage reads that checkout and answers one question for the later steps: *what does every page of this
site say, where in the source does each value come from, and which SEO problems does it have?*

It never edits the client's code. It only writes JSON under `<repo>/seo_reports/`, which keyword research (step 4)
and the on-page / technical SEO proposals (step 5) read through `seo_agents/exploration_report_reader/`.

Almost everything here is deterministic Python. The only model calls are in `llm_gap_resolution/` (small, validated
answers for the few values code could not attribute) and in the deprecated, opt-in `deprecated_llm_category_extractors/`.

Entry point: `CodebaseExplorationWorkflow` / `run_codebase_exploration()` in
[`codebase_exploration_workflow.py`](codebase_exploration_workflow.py). Output contract:
[`docs/site-model.md`](../../../docs/site-model.md).

```sh
python -m seo_agents.codebase_exploration <checkout>                        # repo_context.json + site_model/ + exploration/
python -m seo_agents.codebase_exploration <checkout> --site-url https://x.y  # + raw / rendered / Lighthouse lenses
python -m seo_agents.codebase_exploration <checkout> --render --build        # build + serve in a sandbox, then render
python -m seo_agents.codebase_exploration <checkout> --with-llm-agents       # + 7 deprecated LLM category reports
```

## Run order

`CodebaseExplorationWorkflow` is one sequential LangGraph:

1. **capture_snapshot**: `RepositorySnapshotTool` reads the checkout once (bounded, secrets skipped);
   `SourceIndex` makes it line-addressable. Every later step reuses this one snapshot.
2. **17 SEO signal collectors**, in the order fixed by `COLLECTOR_RUN_ORDER` (seo_signal_collector_factory.py). Each collector stores
   its result under its `name` key; a collector may read the results of collectors that ran before it (`requires`).

   | # | name key (result key)      | collector class                    | SEO category    | requires |
   |---|----------------------------|------------------------------------|-----------------|----------|
   | 1 | `code_exploration`         | `ProjectProfileCollector`          | site inventory  | |
   | 2 | `routes`                   | `RouteCollector`                   | site inventory  | |
   | 3 | `page_inventory`           | `PageInventoryCollector`           | on-page         | |
   | 4 | `keywords`                 | `SourceKeywordCandidatesCollector` | on-page         | page_inventory, routes |
   | 5 | `sitemap_robots`           | `SitemapRobotsCollector`           | technical       | |
   | 6 | `canonicals_redirects`     | `CanonicalsRedirectsCollector`     | technical       | |
   | 7 | `client_diagnostics`       | `ClientRenderingHazardsCollector`  | technical       | |
   | 8 | `rendering_strategy`       | `RenderingStrategyCollector`       | technical       | routes, client_diagnostics |
   | 9 | `performance_web_vitals`   | `PerformanceAssetsCollector`       | technical       | page_inventory, code_exploration |
   | 10 | `https_security_headers`  | `HttpsSecurityHeadersCollector`    | technical       | |
   | 11 | `structured_data`         | `StructuredDataCollector`          | on-page         | |
   | 12 | `mobile_parity`           | `MobileParityCollector`            | technical       | code_exploration |
   | 13 | `hreflang_i18n`           | `HreflangI18nCollector`            | technical       | |
   | 14 | `shareability_link_assets`| `ShareabilityLinkAssetsCollector`  | off-page        | |
   | 15 | `brand_entity_signals`    | `BrandEntitySignalsCollector`      | off-page        | structured_data |
   | 16 | `local_business_presence` | `LocalBusinessPresenceCollector`   | off-page        | structured_data |
   | 17 | `ai_search_readiness`     | `AiSearchReadinessCollector`       | technical       | structured_data, sitemap_robots |

3. **write_repo_context**: `RepoContextWriter` writes all 17 results to `seo_reports/repo_context.json`.
4. **build_site_model**: `SiteModelBuilder` runs the site-model LangGraph
   ([`site_model/site_model_workflow.py`](site_model/site_model_workflow.py) declares every node and edge; one class
   per stage in [`site_model/site_model_stages/`](site_model/site_model_stages/)):
   acquire (element index, framework route adapters) -> build/serve (`SiteBuilderAndServer`) -> URL manifest ->
   measure each page (`PageRenderer`, fanned out per URL) <-> crawl discovery -> attribute (`SourceLens` +
   `ServedValueAttributor`, Lighthouse, link checks, live probes) -> LLM gap resolution (`LlmGapResolver`, built with
   the model provider, fanned out per gap) -> assemble. It writes `seo_reports/site_model/` and
   `seo_reports/exploration/`; the served site is closed once, when the run ends.
5. **run_deprecated_llm_category_extractors**: only with `SEO_RUN_LLM_AGENTS=1` / `--with-llm-agents`.
6. **finish**: rewrites `repo_context.json` with the site-model (and deprecated-extractor) summary.

A failure in a later step keeps every file already written.

## Which collectors are on-page, technical and off-page

- **Site inventory** (what the site is made of): project profile (stack, dependencies, hosting config), routes.
- **On-page** (what each page says): page inventory (title, meta, headings, text, links, media), source keyword
  candidates, structured data (JSON-LD / microdata, the single Schema.org `@type` source).
- **Technical** (can it be crawled, rendered, indexed and loaded fast): sitemap + robots, canonicals + redirects,
  client-rendering hazards, rendering strategy, performance assets (Core Web Vitals causes), HTTPS + security
  headers, mobile parity, hreflang / i18n, AI-search readiness.
- **Off-page** (presence beyond the page): shareability + link assets, brand entity signals, local business presence.

The grouping lives in one place: `COLLECTOR_CLASSES_BY_SEO_CATEGORY` in
[`seo_signal_collectors/seo_signal_collector_factory.py`](seo_signal_collectors/seo_signal_collector_factory.py).
To add a collector: write a `BaseSeoSignalCollector` subclass in the right category folder, add it to that table
and to `COLLECTOR_RUN_ORDER`, map its tools in `shared/config/agent_tool_registry.py`.

## Folders (one line each)

```
codebase_exploration/
├── codebase_exploration_workflow.py   CodebaseExplorationWorkflow: the step-3 LangGraph (run order above)
├── exploration_command_line.py        CLI for a local checkout; __main__.py runs it
├── source_code_analysis/              bottom layer, no model: snapshot + SourceIndex + framework detection
│                                      (repository_snapshot/), element index + safe XML (source_parsing/),
│                                      route adapters (FrameworkRouteAdapterFactory) + route discovery with one
│                                      parser per router syntax (route_discovery/route_declaration_parsers/), page inventory +
│                                      keywords + robots/sitemap parsing (page_content/), SignalProfileRunner
│                                      + comment spans per language (signal_profiles/), character scanners on a SourceTextCursor
│                                      (source_text_scanning/)
├── seo_signal_collectors/             the 17 deterministic collectors in site_inventory_signals/,
│                                      on_page_seo_signals/, technical_seo_signals/, off_page_seo_signals/,
│                                      plus BaseSeoSignalCollector and SeoSignalCollectorFactory
├── live_site_measurement/             SiteBuilderAndServer (site_build_and_serve/: SiteServingStrategyFactory,
│                                      PackageManagerFactory), HttpProbe, PageRenderer, HtmlSummarizer,
│                                      LighthouseAuditor, LinkChecker, live-site probes
├── site_model/                        SiteModelWorkflow (every node and edge, served-site lifecycle) +
│                                      site_model_stages/ (one class per stage), UrlManifestBuilder, SourceLens,
│                                      ServedValueAttributor, SiteModelBuilder (explore_site), site_model_assembly/
│                                      helpers, IssueRanker; receives the collectors' results as ExplorationSignals
│                                      and writes every value as a field record (both in shared/exploration_contract/)
├── llm_gap_resolution/                LlmGapResolver(model_factory): the gap protocol (tasks, answers, order) with
│                                      small-model answers for attribution gaps (validated, cached)
├── exploration_report_writers/        RepoContextWriter, site_model_writer, ExplorationWriter (+ exploration_shards/:
│                                      ExplorationShardBuilder), schema validation
└── deprecated_llm_category_extractors/  DEPRECATED, opt-in: LlmCategoryExtractionWorkflow + LlmCategoryExtractor
                                       (seven model-written extractors), kept for comparison and tests
```

Collaborators are injected through constructors with lazy defaults, so a learner can swap one: e.g.
`CodebaseExplorationWorkflow(element_index_builder=...)`, `explore_site(..., model_factory=...)` (the gap-resolution
model provider), `LlmCategoryExtractionWorkflow(category_extractor_factory=...)`,
`JsxTsxParser(parser_cache=..., visitor_class=...)`, `FrameworkRouteAdapters(adapter_factory=...)`,
`ElementIndexBuilder(parser_factory=..., data_extractor_factory=...)`, `SiteBuilderAndServer(strategy_factory=...)`,
`ReactSourceEvaluationEngine(repo, url, module_loader_class=..., ...)` (deprecated offline extractor).
Dispatch tables are named registries: `GAP_RESULT_APPLIERS_BY_TASK_KIND` (llm_gap_resolution/gap_result_applier.py),
`DECLARED_ROUTE_PARSERS` (route discovery), `ROUTE_ADAPTERS_BY_FRAMEWORK` (one `RouteAdapterRegistration` per
framework), `REDIRECT_PARSERS_BY_FILE_PATTERN` (hosting config files), `JsxElementVisitor.HANDLER_METHOD_BY_NODE_TYPE`,
`METADATA_LITERAL_BUILDER_BY_NODE_TYPE` / `CONSTANT_LITERAL_BUILDER_BY_NODE_TYPE` (tree-sitter node type -> handler). Priority ladders are ordered rule tuples named
`*_RULES_IN_PRIORITY_ORDER` (first matching rule wins), e.g. `LANGUAGE_RULES_IN_PRIORITY_ORDER`,
`EDIT_GROUNDING_RULES_IN_PRIORITY_ORDER`, `SERVED_FILE_STATE_RULES_IN_PRIORITY_ORDER`; the four href classifiers share
`source_code_analysis/page_content/href_kind_rules.py`.

Configuration that this stage reads lives in `shared/config/`: tools per collector / stage in
`agent_tool_registry.py`, model tier per LLM task in `llm_model_settings.py`, gap-resolution and deprecated-extractor
prompts in `prompts/`, regex signal profiles (+ their docs) in `signal_profiles/`.

## Files written to `seo_reports/`

| path | written by | contents |
|------|------------|----------|
| `repo_context.json` | `RepoContextWriter` | the 17 collector results (references + hashes, not file copies), site-model summary |
| `site_model/index.json`, `site_model/site.json`, `site_model/pages/<page_id>.json` | `site_model_writer.write_model` | the page-centric site model: every value with its edit location |
| `exploration/manifest.json`, `summary.json`, `site.json`, `entity.json`, `routes.json`, `pages/<route_id>.json`, `images.json`, `links.json`, `metadata.json`, `structured_data.json`, `performance.json`, `keywords.json` | `ExplorationWriter` | small, planner-friendly shards; `summary.json` holds the ranked issues |
| `exploration/evidence/<ev_id>.json`, `exploration/schemas/*.schema.json` | `ExplorationWriter` | lazy source snippets per edit; JSON Schema per shard |

`SEO_EXPLORATION_DIR` overrides the `exploration/` location. With `--with-llm-agents` the deprecated extractors'
reports are kept in memory and published separately by later steps.
