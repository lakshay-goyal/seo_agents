"""KeywordResearchNodeFactory: builds the LangGraph nodes of keyword research, in graph order, with their collaborators.

Two explicit registries, one per graph, are the one place to add, remove or reorder a node (Open/Closed):

    SITE_NODES_IN_GRAPH_ORDER        outer graph: load -> business_profile -> competitor_discovery -> research_loop
                                     -> map -> write
    PAGE_LOOP_NODES_IN_GRAPH_ORDER   page loop:   generate -> expand -> enrich -> judge -> (generate | finish)

Each row is (node class, the names of the collaborators its constructor receives, in order). The collaborators are:
    'workflow'                 the KeywordResearchWorkflow: lazily built toolkit / generator / judge, settings,
                               build_page_loop(), set_judge_evidence_dir(), and the optional-feature readers
                               generator_extras(), jev_mode(), judge_filters(), costs() (optional-feature Protocols)
    'site_accepted_keywords'   the SiteAcceptedKeywords store shared by the parallel page loops
    'page_brief_selector'      the PageBriefSelector LoadPageBriefsNode reads the exploration JSON with
    'keyword_report_writer'    the KeywordReportWriter WriteKeywordReportsNode writes seo_reports/keywords/ with
The graph node name is each class's `name` attribute (the names are also listed in keyword_research_state.py).
"""

from __future__ import annotations

from seo_agents.keyword_research.keyword_research_nodes.business_profile_node import BusinessProfileNode
from seo_agents.keyword_research.keyword_research_nodes.competitor_discovery_node import CompetitorDiscoveryNode
from seo_agents.keyword_research.keyword_research_nodes.enrich_keyword_metrics_node import EnrichKeywordMetricsNode
from seo_agents.keyword_research.keyword_research_nodes.expand_keyword_candidates_node import ExpandKeywordCandidatesNode
from seo_agents.keyword_research.keyword_research_nodes.finish_page_loop_node import FinishPageLoopNode
from seo_agents.keyword_research.keyword_research_nodes.generate_keyword_candidates_node import GenerateKeywordCandidatesNode
from seo_agents.keyword_research.keyword_research_nodes.judge_keyword_candidates_node import JudgeKeywordCandidatesNode
from seo_agents.keyword_research.keyword_research_nodes.load_page_briefs_node import LoadPageBriefsNode
from seo_agents.keyword_research.keyword_research_nodes.keyword_to_page_mapping_node import KeywordToPageMappingNode
from seo_agents.keyword_research.keyword_research_nodes.research_loop_node import ResearchLoopNode
from seo_agents.keyword_research.keyword_research_nodes.write_keyword_reports_node import WriteKeywordReportsNode


class KeywordResearchNodeFactory:
    """Creates the outer-graph and page-loop nodes of KeywordResearchWorkflow, in graph order."""

    SITE_NODES_IN_GRAPH_ORDER = (
        (LoadPageBriefsNode, ('workflow', 'page_brief_selector')),           # 'load'
        (BusinessProfileNode, ('workflow',)),                                # 'business_profile'
        (CompetitorDiscoveryNode, ('workflow',)),                            # 'competitor_discovery'
        (ResearchLoopNode, ('workflow',)),                                   # 'research_loop'
        (KeywordToPageMappingNode, ('workflow',)),                           # 'map'
        (WriteKeywordReportsNode, ('workflow', 'keyword_report_writer')),    # 'write'
    )
    PAGE_LOOP_NODES_IN_GRAPH_ORDER = (
        (GenerateKeywordCandidatesNode, ('workflow', 'site_accepted_keywords')),   # 'generate'
        (ExpandKeywordCandidatesNode, ('workflow',)),                              # 'expand'
        (EnrichKeywordMetricsNode, ('workflow',)),                                 # 'enrich'
        (JudgeKeywordCandidatesNode, ('workflow', 'site_accepted_keywords')),      # 'judge'
        (FinishPageLoopNode, ()),                                                  # 'finish'
    )

    def __init__(self, workflow, site_accepted_keywords, page_brief_selector, keyword_report_writer):
        """workflow: the KeywordResearchWorkflow the nodes serve; site_accepted_keywords: its SiteAcceptedKeywords;
        page_brief_selector / keyword_report_writer: the reader and writer LoadPageBriefsNode and
        WriteKeywordReportsNode use."""
        self.collaborators = {'workflow': workflow, 'site_accepted_keywords': site_accepted_keywords,
                              'page_brief_selector': page_brief_selector,
                              'keyword_report_writer': keyword_report_writer}

    def create(self, node_name):
        """One node of either graph by its node name (e.g. 'load', 'judge')."""
        for node_class, collaborator_names in self.SITE_NODES_IN_GRAPH_ORDER + self.PAGE_LOOP_NODES_IN_GRAPH_ORDER:
            if node_class.name == node_name:
                return self.build_node(node_class, collaborator_names)
        raise KeyError(node_name)

    def create_site_nodes_in_graph_order(self):
        """The six outer-graph nodes, load ... write, as a tuple."""
        return tuple(self.build_node(node_class, names) for node_class, names in self.SITE_NODES_IN_GRAPH_ORDER)

    def create_page_loop_nodes_in_graph_order(self):
        """The five page-loop nodes, generate ... finish, as a tuple."""
        return tuple(self.build_node(node_class, names) for node_class, names in self.PAGE_LOOP_NODES_IN_GRAPH_ORDER)

    def build_node(self, node_class, collaborator_names):
        return node_class(*(self.collaborators[name] for name in collaborator_names))
