"""DEPRECATED, opt-in: seven LLM category extractors (urls, page_structure, internal_links, media, metadata,
content, eeat) that write model-authored extraction scripts per repository.

Runs only with SEO_RUN_LLM_AGENTS=1 (or `--with-llm-agents` on the exploration CLI). Replaced by the deterministic
seo_signal_collectors/ + site_model/ (with llm_gap_resolution/ for the few gaps code cannot close). Kept for
comparison and for its tests; do not build new features on it. Read in this order:
    llm_category_extraction_workflow.py  LlmCategoryExtractionWorkflow: the LangGraph DAG over the seven categories
    llm_category_extractor.py            LlmCategoryExtractor: one fresh LangChain agent per category
    langchain_repository_tools/          byte-bounded LangChain tools over the in-memory snapshot
    source_context.py                    SourceContextBuilder: deterministic context built once per run
    category_report_verification.py      verify a script's observations are grounded and repeatable (runs it via sandboxed_script/)
    report_contracts.py                  the versioned report contract (also checked before publishing)
    cross_report_references.py           check content references against the other verified reports
    prior_report_handoff.py              hand useful earlier evidence to the next category
    initial_response.py                  InitialResponseParser: initial-HTML views and their reconciliation
    url_origin_resolution.py             origin(), is_route_pattern(), resolve_destination(): URL helpers
    legacy_report_file_names.py          REPORT_FILES: category -> seo_reports/onpage/<file> (the legacy categories)
    runtime_observer.py                  RuntimeObserver: serial per-URL HTTP baselines with a coverage ledger
    page_latency_baseline.py             PageLatencyBaseline: HTTP latency baseline entry point
    sandboxed_script/                    policy, payload, runner + isolated worker for a model-written extractor script
    evidence_bundle/                     queryable evidence bundle over the reports + the read-only inspect CLI
    offline_react_extractor/             static React/Next extractor used by the offline (no-model) mode
"""
