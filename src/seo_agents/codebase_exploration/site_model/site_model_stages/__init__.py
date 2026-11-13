"""Site-model stages: one class per node of the site-model LangGraph.

The nodes and edges (Send fan-out, concurrency, checkpointing) and the run's resources (served sites, gap resolver,
timings) are declared in ../site_model_workflow.py, which creates these stages. Only the gap_worker node (a
SiteModelWorkflow method over LlmGapResolver) calls a model; these stages are deterministic. Each stage imports its
tools on use, keeping importing the graph light. Files in reading order:
    site_model_state.py           SiteModelState: the shared LangGraph state (reducers for the parallel Send branches)
    acquire_stage.py              AcquireStage ('acquire'): snapshot, fingerprint, element index, routes
    build_serve_stage.py          BuildServeStage ('build_serve'): a served copy of the site, or source-only
    url_manifest_stage.py         UrlManifestStage ('url_manifest'): URL manifest + first crawl frontier
    measure_page_stage.py         MeasurePageStage ('measure_page', Send per URL): lenses + internal links
    crawl_discovery_stage.py      CrawlDiscoveryStage ('discover'): next crawl wave; MAX_WAVES
    attribution_stage.py          AttributionStage ('attribute'): source lens, attribution, site checks, gap tasks
    assemble_stage.py             AssembleStage ('assemble'): apply answers, finish pages, site facts, write model
    gap_suggested_instances.py    expand_suggested_instances(): gap-suggested route instances become pages
    crawl_url_selection.py        fetch_url(), ok_paths(): shared by the crawl and attribution stages
"""
