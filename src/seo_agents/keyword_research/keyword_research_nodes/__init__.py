"""The LangGraph nodes of keyword research that have their own logic: one module per node class.

Outer graph (once per site):   LoadPageBriefsNode -> BusinessProfileNode -> CompetitorDiscoveryNode
                               -> ResearchLoopNode -> 'map' -> 'write'
Page loop (one run per page):  GenerateKeywordCandidatesNode -> ExpandKeywordCandidatesNode -> EnrichKeywordMetricsNode
                               -> JudgeKeywordCandidatesNode -> (GenerateKeywordCandidatesNode | FinishPageLoopNode)

The graph wiring (node names, the collaborators each node receives, edges, the should_continue conditional edge) is
in build_graph() / build_page_loop() of ../keyword_research_workflow.py; 'map' and 'write' are two short methods
there. A node receives only what it uses: KeywordResearchComponents (lazy toolkit / generator / judge), the
SiteAcceptedKeywords store, the PageBriefSelector, the compiled page loop or an SEO_KEYWORD_* limit.
Files in reading order (class, its graph node name in brackets):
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
    site_accepted_keywords.py             SiteAcceptedKeywords: every page's accepts, shared by the page threads
    page_candidate_pool.py                admit(), relevance_order(): the per-page candidate pool helpers
"""
