"""Step 6 of the pipeline: the off-page SEO workflow (LangGraph, one straight line). Read this file top to bottom.

    START
      -> load          TargetSiteProfileBuilder: brand, topics, pages, assets, competitors from seo_reports/ (no client
                       source); open the ledger; budgeted DiscoveryContext; which data sources are available
      -> competitors   CompetitorIntelligenceCollector: business vs search vs link-profile competitors (with evidence)
      -> discover      9 strategies (OpportunityDiscoveryStrategyFactory): competitor gap, resource pages, broken links,
                       unlinked mentions, digital PR, guest contributions, partnerships, citations, communities
      -> deduplicate   OpportunityDeduplicator: one entry per prospect, every source's evidence kept
      -> evaluate      PublisherPageInspector + PublisherCredibilityEvaluator: 6 weighted factors (unknown != bad)
                       and a separate SpamRiskAssessor (critical -> rejected, high -> manual review)
      -> prioritize    OpportunityMatcher (best client page) + OpportunityPrioritizer (action category, priority)
      -> outreach      OutreachDraftPreparer: public contact routes, personalised drafts (model or template),
                       deterministic validation; NOTHING is sent
      -> ledger        OutreachLedger: idempotent upsert, state machine, saved to ledger.json
      -> monitor       PlacementMonitor + BacklinkVerifier: live checks of reported / verified links
      -> measure       OffPagePerformanceReporter: funnel, backlinks, GA4 referrals, Search Console windows
      -> write         OffPageReportWriter -> seo_reports/offpage/
    END

Deterministic code does the data work (validation, deduplication, scoring, state changes, link checks, metrics); a
model is used only to word outreach drafts, and its output is validated against the evidence packet.

Human-only actions (approve, send, record responses and placements) are CLI subcommands in __main__.py that operate
on the same ledger; `monitor` re-runs only the live checks and measurement (for cron or a scheduled agent).

Re-running is safe: opportunity ids are stable, the ledger never overwrites entries a person has acted on, drafts
are reused when their inputs did not change, and page fetches / provider calls are cached on disk.
"""

from __future__ import annotations

import os
from pathlib import Path

from langgraph.graph import END, START, StateGraph

from seo_agents.off_page_seo.backlink_monitoring.placement_monitor import PlacementMonitor
from seo_agents.off_page_seo.off_page_component_factory import OffPageComponentFactory
from seo_agents.off_page_seo.off_page_nodes.off_page_node_factory import OffPageNodeFactory
from seo_agents.off_page_seo.off_page_report_output.off_page_report_writer import OffPageReportWriter
from seo_agents.off_page_seo.off_page_seo_state import OffPageSeoState
from seo_agents.off_page_seo.opportunity_evaluation.opportunity_deduplicator import OpportunityDeduplicator
from seo_agents.off_page_seo.opportunity_evaluation.opportunity_matcher import OpportunityMatcher
from seo_agents.off_page_seo.opportunity_evaluation.opportunity_prioritizer import OpportunityPrioritizer
from seo_agents.off_page_seo.opportunity_evaluation.publisher_credibility_evaluator import PublisherCredibilityEvaluator
from seo_agents.off_page_seo.outreach_preparation.contact_route_finder import ContactRouteFinder
from seo_agents.off_page_seo.outreach_preparation.outreach_draft_preparer import OutreachDraftPreparer
from seo_agents.off_page_seo.performance_measurement.off_page_performance_reporter import OffPagePerformanceReporter
from seo_agents.off_page_seo.publisher_inspection.publisher_page_inspector import PublisherPageInspector
from seo_agents.off_page_seo.site_intelligence.competitor_intelligence_collector import CompetitorIntelligenceCollector
from seo_agents.off_page_seo.site_intelligence.target_site_profile_builder import TargetSiteProfileBuilder
from seo_agents.shared.observability.workflow_node_logging import logged_workflow_node
from seo_agents.shared.workflow_support.step_logger import done, start
from seo_agents.shared.workflow_support.utc_timestamp import utc_now_iso_with_z_suffix

_NOT_BUILT = object()


def default_out_dir(reports_dir):
    root = Path(reports_dir)
    return root.parent / 'offpage' if root.name == 'site_model' else root / 'offpage'


class OffPageSeoWorkflow:
    """Components are injected or built lazily by `component_factory` (OffPageComponentFactory by default).

    Injectable: page_client, web_search, backlinks, hunter, search_console, analytics, llm_outreach_writer, settings,
    strategies (a list), now (clock returning ISO-8601 UTC). Pass `llm_outreach_writer=None` explicitly to force the
    template writer; omit it to let the factory decide."""

    COMPONENTS = ('page_client', 'web_search', 'backlinks', 'hunter', 'search_console', 'analytics', 'llm_outreach_writer',
                  'settings')

    def __init__(self, *, component_factory=None, strategies=None, now=utc_now_iso_with_z_suffix, profile_builder=None,
                 report_writer=None, node_factory_class=None, **components):
        unknown = set(components) - set(self.COMPONENTS)
        if unknown:
            raise TypeError('unknown OffPageSeoWorkflow components: ' + ', '.join(sorted(unknown)))
        self.component_factory = component_factory or OffPageComponentFactory()
        self._components = {name: components.get(name, _NOT_BUILT) for name in self.COMPONENTS}
        self._strategies = strategies
        self.now = now
        self.profile_builder = profile_builder or TargetSiteProfileBuilder()
        self.competitor_collector = CompetitorIntelligenceCollector()
        self.deduplicator = OpportunityDeduplicator()
        self.inspector = PublisherPageInspector()
        self.matcher = OpportunityMatcher()
        self.prioritizer = OpportunityPrioritizer()
        self.placement_monitor = PlacementMonitor()
        self.performance_reporter = OffPagePerformanceReporter()
        self.report_writer = report_writer or OffPageReportWriter()
        self.node_factory = (node_factory_class or OffPageNodeFactory)(self)
        self._evaluator = None

    # ------------------------------------------------------------ components (lazy)
    def component(self, name):
        if self._components[name] is _NOT_BUILT:
            create = {'page_client': self.component_factory.create_page_client,
                      'web_search': self.component_factory.create_web_search,
                      'backlinks': self.component_factory.create_backlinks,
                      'hunter': self.component_factory.create_hunter,
                      'search_console': self.component_factory.create_search_console,
                      'analytics': self.component_factory.create_analytics,
                      'llm_outreach_writer': self.component_factory.create_llm_outreach_writer,
                      'settings': self.component_factory.create_settings}[name]
            self._components[name] = create()
        return self._components[name]

    page_client = property(lambda self: self.component('page_client'))
    web_search = property(lambda self: self.component('web_search'))
    backlinks = property(lambda self: self.component('backlinks'))
    hunter = property(lambda self: self.component('hunter'))
    search_console = property(lambda self: self.component('search_console'))
    analytics = property(lambda self: self.component('analytics'))
    llm_outreach_writer = property(lambda self: self.component('llm_outreach_writer'))
    settings = property(lambda self: self.component('settings'))

    @property
    def evaluator(self):
        if self._evaluator is None:
            self._evaluator = PublisherCredibilityEvaluator(self.settings.score_weights)
        return self._evaluator

    def strategies(self, only=None):
        if self._strategies is not None:
            wanted = set(only or [])
            return [s for s in self._strategies if not wanted or s.name in wanted]
        return self.component_factory.create_strategies(only)

    def create_outreach_preparer(self):
        return OutreachDraftPreparer(ContactRouteFinder(self.hunter), llm_writer=self.llm_outreach_writer)

    # ------------------------------------------------------------ graph
    def build_graph(self):
        graph = StateGraph(OffPageSeoState)
        previous = START
        for node in self.node_factory.create_all_in_graph_order():
            # Every node runs inside a 'workflow_node' span of the agent run log ('offpage.load', 'offpage.discover').
            graph.add_node(node.name, logged_workflow_node('offpage', node.name, node))
            graph.add_edge(previous, node.name)
            previous = node.name
        graph.add_edge(previous, END)
        return graph.compile()

    def run(self, reports_dir, *, out_dir=None, site_url=None, competitors=None, strategies=None, ledger_path=None):
        out_dir = str(out_dir or default_out_dir(reports_dir))
        ledger_path = str(ledger_path or os.getenv('SEO_OFFPAGE_LEDGER') or Path(out_dir) / 'ledger.json')
        begun = start('off-page SEO workflow')
        state = self.build_graph().invoke({'reports_dir': str(reports_dir), 'out_dir': out_dir, 'site_url': site_url,
                                           'cli_competitors': list(competitors or []), 'strategies': list(strategies or []),
                                           'ledger_path': ledger_path})
        done('off-page SEO workflow', begun)
        return {**state, 'out_dir': out_dir}

    def run_monitoring(self, reports_dir, *, out_dir=None, site_url=None, ledger_path=None):
        """Only load -> monitor -> measure, then rewrite monitoring.json + measurement.json (no discovery, no new
        drafts). This is the repeatable check to schedule (cron, CI or a scheduled agent)."""
        from seo_agents.off_page_seo.off_page_nodes.load_target_site_node import LoadTargetSiteNode
        from seo_agents.off_page_seo.off_page_nodes.measure_performance_node import MeasurePerformanceNode
        from seo_agents.off_page_seo.off_page_nodes.monitor_placements_node import MonitorPlacementsNode
        from seo_agents.off_page_seo.off_page_report_output.off_page_report_writer import OFFPAGE_REPORT_SCHEMA, write_json
        out_dir = str(out_dir or default_out_dir(reports_dir))
        state = {'reports_dir': str(reports_dir), 'out_dir': out_dir, 'site_url': site_url,
                 'ledger_path': str(ledger_path or os.getenv('SEO_OFFPAGE_LEDGER') or Path(out_dir) / 'ledger.json')}
        for node in (LoadTargetSiteNode(self), MonitorPlacementsNode(self), MeasurePerformanceNode(self)):
            state.update(node(state))
        write_json(Path(out_dir) / 'monitoring.json', {'schema': OFFPAGE_REPORT_SCHEMA, 'events': state['monitoring_events']})
        write_json(Path(out_dir) / 'measurement.json', {'schema': OFFPAGE_REPORT_SCHEMA, **state['measurement']})
        return state
