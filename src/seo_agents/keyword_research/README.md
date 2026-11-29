# keyword_research: step 4 of the pipeline

Finds, measures, judges and maps keywords for every page of the site. Every number comes from a data provider and
carries its provenance. The model proposes keywords but never invents metrics. Jev (TypeSafe) answers small yes/no
judgments, and an explicit decision table in code decides whether each keyword is accepted, rejected or sent to review.

```
python -m seo_agents.keyword_research <seo_reports dir> [--country US --location-code 2840 --language en]
    [--competitor domain ...] [--pages ID|URL ...] [--max-iterations N] [--out DIR] [--site-url URL]
```

Needs `OPENROUTER_API_KEY` for the generator. Provider credentials (DataForSEO, Google Ads, Search Console) and
`TYPESAFE_API_KEY` (Jev) are optional. Without them the run is degraded, and keywords that need data end up as `review`.

## What it reads

The exploration output in `seo_reports/` (step 3), through `exploration_report_reader/`, plus the keyword data APIs
in `external_service_clients/keyword_data_apis/`.

## Run order (`keyword_research_workflow.py`, `KeywordResearchWorkflow`)

Outer graph, once per site:

1. `load`: `PageBriefSelector` builds one `PageBrief` per page and finds the available providers.
2. `business_profile`: one business profile for the whole site, from the model.
3. `competitor_discovery`: competitor URLs, their ranking keywords and Search Console queries for each page.
4. `research_loop`: runs the page loop below for every page, in parallel.
5. `map`: `KeywordToPageAssigner` gives one primary keyword per page and guards against cannibalization.
6. `write`: `KeywordReportWriter` writes `seo_reports/keywords/`.

Page loop, one subgraph per page:
`generate -> expand -> enrich -> judge`. It goes back to `generate` until the quota is met, the iteration budget is
used up, or no new candidates appear. Then `finish` runs.

## Files and folders

- `keyword_research_workflow.py`: wires both graphs in `build_graph()` and `build_page_loop()`: each node name next to
  the node and the collaborators it receives. The two short steps `map` and `write` are its methods
  `map_keywords_to_pages()` and `write_keyword_reports()`.
- `keyword_research_components.py`: `KeywordResearchComponents` holds the toolkit, generator and judge (from the
  constructor, or built on first use by `KeywordResearchComponentFactory`) and reads their optional features. Nodes
  receive this object, not the workflow.
- `keyword_research_nodes/`: one module per node class with its own logic (`load_page_briefs_node.py`,
  `business_profile_node.py`, `competitor_discovery_node.py`, `research_loop_node.py`,
  `generate_keyword_candidates_node.py` ... `finish_page_loop_node.py`).
  `SiteAcceptedKeywords` shares each page's accepted keywords between the parallel page loops.
- `keyword_research_state.py`: the state types, node names, loop stop rule and `should_continue` edge.
- `keyword_research_settings.py`: market, targets and `SEO_KEYWORD_*` limits.
- `keyword_research_component_factory.py`: the default `KeywordDataAggregator`, `LlmKeywordGenerator` and
  `JevKeywordJudge`.
- `keyword_domain_models.py`: the data types (enums and dataclasses) every sub-package codes against.
- `keyword_research_protocols.py`: the three component Protocols (+ the optional `KeywordGeneratorWithResearchContext`).
- `keyword_report_metadata_types.py`: the optional reporting-feature Protocols (`Reports*`, see below).
- `page_brief_selector.py`: turns the exploration JSON into page briefs plus the site packet.
- `keyword_text_normalization.py`: normalize, tokenize and extract domains.
- `keyword_data_collection/`: `KeywordDataAggregator` over DataForSEO, Google Ads, Search Console, Trends and
  Autocomplete. `KeywordDataProviderFactory` builds those clients from env. `enrich()` runs one enrichment strategy
  per metrics provider (`DataForSeoKeywordEnrichment`, `GoogleAdsKeywordEnrichment`, `SearchConsoleKeywordEnrichment`),
  in the order of `KeywordEnrichmentStrategyFactory`.
- `keyword_candidate_generation/`: the model-based business profile and keyword candidates (`KeywordSkillWriter`), and
  the deterministic validators of the model's answers (`business_profile_validation.py`, `candidate_validation.py`,
  `keyword_text_checks.py`, `metric_field_guard.py`, `keyword_generation_limits.py`).
  Prompts live in `shared/config/prompts/keyword_research/`.
- `keyword_evaluation/`: hard gates, the Jev question catalog, the accept/reject decision table and the composite score.
- `keyword_page_assignment/`: site-wide keyword-to-page assignment. `KeywordToPageAssigner` composes
  `CannibalizationResolver`, `PrimaryKeywordSelector` and `PageKeywordPlanBuilder` (with `ContentGapFinder` and
  `TopicClusterBuilder`); all three are constructor parameters.
- `keyword_report_output/`: the writer for every output file.

## Components and their optional features

The workflow needs three components, each described by a Protocol in `keyword_research_protocols.py`: a `ResearchToolkit` (default
`KeywordDataAggregator`), a `KeywordGenerator` (default `LlmKeywordGenerator`) and a `KeywordJudge` (default
`JevKeywordJudge`). Tests inject small fakes that implement only these three.

Extra features are optional, and each one is its own small Protocol (Interface Segregation).
`KeywordResearchComponents` checks for a feature with `isinstance(component, Protocol)` before it uses it:

| Protocol | Member | Who has it | Used for |
| --- | --- | --- | --- |
| `KeywordGeneratorWithResearchContext` | `optional_generate_arguments` | `LlmKeywordGenerator` | `generate()` also gets `competitor_evidence` / `site_pages` |
| `ReportsGenerationMetadata` | `last_meta` | `LlmKeywordGenerator` | an empty answer with `last_meta['failed']` becomes a page error |
| `ReportsJevMode` | `mode` | `JevKeywordJudge` | `jev_mode` in `summary.json` |
| `ReportsJudgeFilters` | `filters` | (none yet) | `filters.judge` in `keyword_map.json` |
| `ReportsCosts` | `usage` | (none yet) | `costs` in `summary.json` |

`isinstance()` on these Protocols only checks that the member exists. It does not check its type or value.

The reader and the writer are injectable too: the workflow constructor takes `page_brief_selector` (default
`PageBriefSelector`, handed to `LoadPageBriefsNode`) and `keyword_report_writer` (default `KeywordReportWriter`, used by
the `write` step).

## What it writes (`seo_reports/keywords/`)

- `keyword_research.csv`: every candidate, with an empty cell for each unknown metric.
- `keyword_map.json`: the per-page keyword plan. Step 5 (`seo_optimization`) reads it.
- `pages/<page_id>.json`: the full audit trail for each page.
- `summary.json` / `summary.md`
- `jev/`: Jev payload logs.
