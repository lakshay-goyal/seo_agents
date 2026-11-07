"""Pipeline step 3, codebase exploration: read the client repository and write SEO evidence to seo_reports/.

Entry point: `CodebaseExplorationWorkflow` / `run_codebase_exploration()` in codebase_exploration_workflow.py.
Learner's guide (run order, folders, output files): README.md in this package.

Read in this order:
    codebase_exploration_workflow.py   the LangGraph workflow: snapshot -> 17 collectors -> repo_context.json ->
                                       site model -> optional deprecated LLM extractors
    exploration_command_line.py        `python -m seo_agents.codebase_exploration <path>` (local checkout, no PR)
    __main__.py                        runs the command line
    source_code_analysis/              bottom layer: snapshot, parsers, route discovery, page content, signal profiles
    seo_signal_collectors/             17 deterministic collectors (site inventory, on-page, technical, off-page)
    live_site_measurement/             build/serve the site, render pages, Lighthouse, link checks, HTTP probes
    site_model/                        page-centric site model (its own LangGraph) built from source + measurements
    llm_gap_resolution/                the only LLM step here: small-model answers for gaps code could not resolve
    exploration_report_writers/        write repo_context.json, site_model/ and exploration/ (schema-validated)
    deprecated_llm_category_extractors/  DEPRECATED, opt-in (SEO_RUN_LLM_AGENTS=1) LLM category extractors
"""
