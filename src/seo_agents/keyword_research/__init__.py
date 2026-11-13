"""Step 4 of the pipeline: keyword research. Reads the exploration JSON (seo_reports/) and writes seo_reports/keywords/
(keyword_research.csv, keyword_map.json, pages/, summary). Step 5 (seo_optimization) reads keyword_map.json.

Entry point: `KeywordResearchWorkflow` / `run_keyword_research()` in keyword_research_workflow.py. See README.md.
Imports are lazy so the sub-packages can import keyword_domain_models without pulling in LangGraph.

Files and folders, in reading order:
    keyword_research_workflow.py           KeywordResearchWorkflow: outer graph + per-page loop subgraph wiring, and the
                                           two short steps 'map' and 'write'
    keyword_research_nodes/                one module per LangGraph node that has its own logic
    keyword_research_components.py         KeywordResearchComponents: lazy toolkit / generator / judge + optional features
    keyword_research_state.py              the two state types, node names, needs_for / stop_reason / should_continue
    keyword_research_settings.py           market, targets and SEO_KEYWORD_* limits from CLI / env
    keyword_research_component_factory.py  KeywordResearchComponentFactory: default toolkit / generator / judge
    keyword_domain_models.py               the data types (enums + dataclasses) every sub-package codes against
    keyword_research_protocols.py          ResearchToolkit / KeywordGenerator / KeywordJudge (+ the optional
                                           KeywordGeneratorWithResearchContext): the component interfaces
    keyword_report_metadata_types.py       optional reporting features: ReportsGenerationMetadata, ReportsJevMode,
                                           ReportsJudgeFilters, ReportsCosts
    page_brief_selector.py                 PageBriefSelector: exploration JSON -> one PageBrief per page + site packet
    keyword_text_normalization.py          keyword text helpers (normalize, stemmed_content_token_set, host_without_www_or_none)
    keyword_data_collection/               provider data (DataForSEO, Google Ads, GSC, Trends, Autocomplete)
    keyword_candidate_generation/          LLM business profile + keyword candidates
    keyword_evaluation/                    gates + Jev judgments + decision table
    keyword_page_assignment/               site-wide keyword -> page map
    keyword_report_output/                 seo_reports/keywords/ writer
    __main__.py                            CLI: python -m seo_agents.keyword_research <seo_reports dir>
"""

__all__ = ['KeywordResearchWorkflow', 'build_keyword_research_graph', 'run_keyword_research']


def __getattr__(name):
    if name in __all__:
        from seo_agents.keyword_research import keyword_research_workflow
        return getattr(keyword_research_workflow, name)
    raise AttributeError(name)
