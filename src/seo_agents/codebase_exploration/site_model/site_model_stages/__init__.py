"""Site-model stages: one class per node of the site-model LangGraph, built by SiteModelStageFactory.

The graph wiring (edges, Send fan-out, concurrency, checkpointing) is in ../site_model_workflow.py. Only
LlmGapResolutionStage calls a model; the other stages are deterministic. Each stage takes its tools as constructor
parameters (default: imported and created on use, keeping the graph import light); the factory passes injected ones
via `stage_collaborators`. Files in reading order:
    site_model_state.py           SiteModelState: the shared LangGraph state (reducers for the parallel Send branches)
    site_model_stage_factory.py   SiteModelStageFactory: the eight stages in run order, sharing one LlmGapResolver
    acquire_stage.py              AcquireStage ('acquire'): snapshot, fingerprint, element index, routes
    build_serve_stage.py          BuildServeStage ('build_serve'): a served copy of the site, or source-only
    url_manifest_stage.py         UrlManifestStage ('url_manifest'): URL manifest + first crawl frontier
    measure_page_stage.py         MeasurePageStage ('measure_page', Send per URL): lenses + internal links
    crawl_discovery_stage.py      CrawlDiscoveryStage ('discover'): next crawl wave; MAX_WAVES
    attribution_stage.py          AttributionStage ('attribute'): source lens, attribution, site checks, gap tasks
    llm_gap_resolution_stage.py   LlmGapResolutionStage ('gap_worker', Send per task): LlmGapResolver.solve
    assemble_stage.py             AssembleStage ('assemble'): apply answers, finish pages, site facts, write model
    gap_suggested_instances.py    expand_suggested_instances(): gap-suggested route instances become pages
    crawl_url_selection.py        fetch_url(), ok_paths(): shared by the crawl and attribution stages
"""
