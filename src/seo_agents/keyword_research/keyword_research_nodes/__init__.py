"""The LangGraph nodes of keyword research: one module per node class, built by KeywordResearchNodeFactory.

Outer graph (once per site):   LoadPageBriefsNode -> BusinessProfileNode -> CompetitorDiscoveryNode
                               -> ResearchLoopNode -> KeywordToPageMappingNode -> WriteKeywordReportsNode
Page loop (one run per page):  GenerateKeywordCandidatesNode -> ExpandKeywordCandidatesNode -> EnrichKeywordMetricsNode
                               -> JudgeKeywordCandidatesNode -> (GenerateKeywordCandidatesNode | FinishPageLoopNode)

The graph wiring (edges, the should_continue conditional edge) is in ../keyword_research_workflow.py.
Files in reading order (class, its graph node `name` in brackets):
    keyword_research_node_factory.py      KeywordResearchNodeFactory: both node registries in graph order + collaborators
    load_page_briefs_node.py              LoadPageBriefsNode ('load'): exploration JSON -> PageBriefs, providers, Jev mode
    business_profile_node.py              BusinessProfileNode ('business_profile'): one business profile per site
    competitor_discovery_node.py          CompetitorDiscoveryNode ('competitor_discovery'): competitor + GSC keywords
    research_loop_node.py                 ResearchLoopNode ('research_loop'): the page loop for every page, in parallel
    generate_keyword_candidates_node.py   GenerateKeywordCandidatesNode ('generate'): generator candidates for the
                                          remaining needs
    expand_keyword_candidates_node.py     ExpandKeywordCandidatesNode ('expand'): provider expansions + questions fill
                                          the batch
    enrich_keyword_metrics_node.py        EnrichKeywordMetricsNode ('enrich'): provider metrics + Google Trends for the
                                          batch
    judge_keyword_candidates_node.py      JudgeKeywordCandidatesNode ('judge'): one verdict -> one KeywordRecord per
                                          candidate
    finish_page_loop_node.py              FinishPageLoopNode ('finish'): stop reason; unjudged pool items become
                                          `unevaluated`
    keyword_to_page_mapping_node.py       KeywordToPageMappingNode ('map'): KeywordToPageAssigner -> the site-wide
                                          keyword map
    write_keyword_reports_node.py         WriteKeywordReportsNode ('write'): KeywordReportWriter -> seo_reports/keywords/
    site_accepted_keywords.py             SiteAcceptedKeywords: every page's accepts, shared by the page threads
    page_candidate_pool.py                admit(), relevance_order(): the per-page candidate pool helpers
"""
