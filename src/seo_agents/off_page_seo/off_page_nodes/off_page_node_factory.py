"""OffPageNodeFactory: the off-page workflow's nodes in graph order (the one place to add, remove or reorder one).

    load -> competitors -> discover -> deduplicate -> evaluate -> prioritize -> outreach -> ledger -> monitor
         -> measure -> write

Every node receives the OffPageSeoWorkflow, which owns the (lazily built) components.
"""

from __future__ import annotations

from seo_agents.off_page_seo.off_page_nodes.competitor_intelligence_node import CompetitorIntelligenceNode
from seo_agents.off_page_seo.off_page_nodes.deduplicate_opportunities_node import DeduplicateOpportunitiesNode
from seo_agents.off_page_seo.off_page_nodes.discover_opportunities_node import DiscoverOpportunitiesNode
from seo_agents.off_page_seo.off_page_nodes.evaluate_opportunities_node import EvaluateOpportunitiesNode
from seo_agents.off_page_seo.off_page_nodes.load_target_site_node import LoadTargetSiteNode
from seo_agents.off_page_seo.off_page_nodes.measure_performance_node import MeasurePerformanceNode
from seo_agents.off_page_seo.off_page_nodes.monitor_placements_node import MonitorPlacementsNode
from seo_agents.off_page_seo.off_page_nodes.prepare_outreach_node import PrepareOutreachNode
from seo_agents.off_page_seo.off_page_nodes.prioritize_opportunities_node import PrioritizeOpportunitiesNode
from seo_agents.off_page_seo.off_page_nodes.update_ledger_node import UpdateLedgerNode
from seo_agents.off_page_seo.off_page_nodes.write_off_page_reports_node import WriteOffPageReportsNode


class OffPageNodeFactory:
    NODES_IN_GRAPH_ORDER = (
        LoadTargetSiteNode,               # 'load'
        CompetitorIntelligenceNode,       # 'competitors'
        DiscoverOpportunitiesNode,        # 'discover'
        DeduplicateOpportunitiesNode,     # 'deduplicate'
        EvaluateOpportunitiesNode,        # 'evaluate'
        PrioritizeOpportunitiesNode,      # 'prioritize'
        PrepareOutreachNode,              # 'outreach'
        UpdateLedgerNode,                 # 'ledger'
        MonitorPlacementsNode,            # 'monitor'
        MeasurePerformanceNode,           # 'measure'
        WriteOffPageReportsNode,          # 'write'
    )

    def __init__(self, workflow):
        self.workflow = workflow

    def create_all_in_graph_order(self):
        return [node_class(self.workflow) for node_class in self.NODES_IN_GRAPH_ORDER]
