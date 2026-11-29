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

Each node is one step method of OffPageSeoWorkflow (load_target_site ... write_reports). steps_in_graph_order()
pairs every graph node name with its step and is the one place the graph is wired. A step takes the state and
returns the keys it updates; the components it uses are named in its body.

Deterministic code does the data work (validation, deduplication, scoring, state changes, link checks, metrics); a
model is used only to word outreach drafts, and its output is validated against the evidence packet.

Human-only actions (approve, send, record responses and placements) are CLI subcommands in __main__.py that operate
on the same ledger; `monitor` re-runs only the live checks and measurement (for cron or a scheduled agent).

Re-running is safe: opportunity ids are stable, the ledger never overwrites entries a person has acted on, drafts
are reused when their inputs did not change, and page fetches / provider calls are cached on disk.
"""

from __future__ import annotations

from collections import Counter
from pathlib import Path

from langgraph.graph import END, START, StateGraph

from seo_agents.off_page_seo.backlink_monitoring.backlink_verifier import BacklinkVerifier
from seo_agents.off_page_seo.backlink_monitoring.placement_monitor import PlacementMonitor
from seo_agents.off_page_seo.off_page_component_factory import OffPageComponentFactory
from seo_agents.off_page_seo.off_page_domain_models import ActionCategory
from seo_agents.off_page_seo.off_page_report_output.off_page_report_writer import (OFFPAGE_REPORT_SCHEMA, OffPageReportWriter,
                                                                                   write_json)
from seo_agents.off_page_seo.off_page_seo_state import OffPageSeoState
from seo_agents.off_page_seo.opportunity_discovery.discovery_context import DiscoveryContext
from seo_agents.off_page_seo.opportunity_evaluation.opportunity_deduplicator import OpportunityDeduplicator
from seo_agents.off_page_seo.opportunity_evaluation.opportunity_matcher import OpportunityMatcher
from seo_agents.off_page_seo.opportunity_evaluation.opportunity_prioritizer import OpportunityPrioritizer
from seo_agents.off_page_seo.opportunity_evaluation.publisher_credibility_evaluator import PublisherCredibilityEvaluator
from seo_agents.off_page_seo.outreach_ledger.outreach_ledger import OutreachLedger
from seo_agents.off_page_seo.outreach_preparation.contact_route_finder import ContactRouteFinder
from seo_agents.off_page_seo.outreach_preparation.outreach_draft_preparer import OutreachDraftPreparer
from seo_agents.off_page_seo.performance_measurement.off_page_performance_reporter import OffPagePerformanceReporter
from seo_agents.off_page_seo.publisher_inspection.publisher_page_inspector import PublisherPageInspector
from seo_agents.off_page_seo.site_intelligence.competitor_intelligence_collector import CompetitorIntelligenceCollector
from seo_agents.off_page_seo.site_intelligence.target_site_profile_builder import TargetSiteProfileBuilder
from seo_agents.shared.errors.error_reporting import describe_error
from seo_agents.shared.observability.workflow_node_logging import logged_workflow_node
from seo_agents.shared.workflow_support.step_logger import done, log, start
from seo_agents.shared.workflow_support.utc_timestamp import utc_now_iso_with_z_suffix
from seo_agents.utils.config import setting_text

_NOT_BUILT = object()


def default_out_dir(reports_dir):
    root = Path(reports_dir)
    return root.parent / 'offpage' if root.name == 'site_model' else root / 'offpage'


class OffPageSeoWorkflow:
    """Components are injected or built lazily by `component_factory` (OffPageComponentFactory by default).

    Injectable: page_client, web_search, backlinks, hunter, search_console, analytics, llm_outreach_writer, settings,
    strategies (a list), now (clock returning ISO-8601 UTC), profile_builder, report_writer. Pass
    `llm_outreach_writer=None` explicitly to force the template writer; omit it to let the factory decide."""

    COMPONENTS = ('page_client', 'web_search', 'backlinks', 'hunter', 'search_console', 'analytics', 'llm_outreach_writer',
                  'settings')

    def __init__(self, *, component_factory=None, strategies=None, now=utc_now_iso_with_z_suffix, profile_builder=None,
                 report_writer=None, **components):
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

    # ------------------------------------------------------------ steps (one graph node each, in graph order)
    def load_target_site(self, state):
        """'load': read seo_reports/ into a TargetSiteProfile, open the ledger, set up the budgeted DiscoveryContext
        and record which data sources are available this run."""
        profile = self.profile_builder.build(state['reports_dir'], state.get('site_url'), state.get('cli_competitors') or [])
        context = DiscoveryContext(page_client=self.page_client, web_search=self.web_search, backlinks=self.backlinks,
                                   settings=self.settings, now=self.now)
        ledger = OutreachLedger(state['ledger_path'], now=self.now)
        sources = {name: bool(getattr(component, 'available', component is not None)) for name, component in (
            ('web_search', self.web_search), ('dataforseo_backlinks', self.backlinks), ('hunter', self.hunter),
            ('search_console', self.search_console), ('ga4', self.analytics),
            ('llm_outreach_writer', self.llm_outreach_writer))}
        sources['public_page_fetch'] = bool(getattr(self.page_client, 'enabled', True))
        log('off-page: client ' + str(profile.domain) + ', ' + str(len(profile.pages)) + ' pages, sources '
            + ', '.join(k for k, v in sources.items() if v))
        return {'profile': profile, 'context': context, 'ledger': ledger, 'data_sources': sources,
                'warnings': list(profile.warnings), 'errors': []}

    def collect_competitors(self, state):
        """'competitors': business, search and link-profile competitors, each with evidence."""
        competitors = self.competitor_collector.collect(state['profile'], state['context'])
        log('off-page: ' + str(len(competitors)) + ' competitors: ' + ', '.join(c.domain for c in competitors))
        return {'competitors': competitors}

    def discover_opportunities(self, state):
        """'discover': run every discovery strategy in order. A failing strategy is recorded in `errors` and the
        others still run (partial results are better than none)."""
        found, errors = [], list(state.get('errors') or [])
        for strategy in self.strategies(state.get('strategies')):
            try:
                opportunities = strategy.discover(state['profile'], state['competitors'], state['context'])
            except Exception as error:  # noqa: BLE001 - one strategy must not stop the others
                errors.append(strategy.name + ': ' + describe_error(error, 200))
                continue
            log(f'off-page: {strategy.name} found {len(opportunities)}')
            found.extend(opportunities)
        return {'opportunities': found, 'errors': errors}

    def deduplicate_opportunities(self, state):
        """'deduplicate': merge the same prospect found by several sources, keeping every source's evidence."""
        opportunities, stats = self.deduplicator.deduplicate(state.get('opportunities') or [])
        return {'opportunities': opportunities, 'dedupe_stats': stats}

    def evaluate_opportunities(self, state):
        """'evaluate': inspect each prospect page once, then score credibility and assess spam risk."""
        profile, context = state['profile'], state['context']
        errors = list(state.get('errors') or [])
        for opportunity in state.get('opportunities') or []:
            try:
                self.inspector.inspect(opportunity, context, profile.domain)
                opportunity.evaluation = self.evaluator.evaluate(opportunity, profile)
            except Exception as error:  # noqa: BLE001 - one bad prospect must not stop the stage
                opportunity.evaluation = None   # unevaluated -> requires additional verification, never ready
                errors.append('evaluate ' + opportunity.id + ': ' + describe_error(error, 160))
        return {'opportunities': state.get('opportunities') or [], 'errors': errors}

    def prioritize_opportunities(self, state):
        """'prioritize': match each opportunity to a client page, choose its action category and priority (risk
        first, then data sufficiency, page fit and score), then sort by priority."""
        opportunities = state.get('opportunities') or []
        errors = list(state.get('errors') or [])
        for opportunity in opportunities:
            try:
                opportunity.match = self.matcher.match(opportunity, state['profile'])
                self.prioritizer.prioritize(opportunity, self.settings)
            except Exception as error:  # noqa: BLE001 - one bad prospect must not stop the stage
                opportunity.action = ActionCategory.MANUAL_REVIEW
                opportunity.action_reasons = ['could not be prioritised: ' + describe_error(error, 120)]
                errors.append('prioritize ' + opportunity.id + ': ' + describe_error(error, 160))
        opportunities.sort(key=lambda o: (-o.priority, o.id))
        return {'opportunities': opportunities, 'errors': errors}

    def prepare_outreach(self, state):
        """'outreach': public contact routes and approval-gated drafts for the best ready opportunities."""
        preparer = OutreachDraftPreparer(ContactRouteFinder(self.hunter), llm_writer=self.llm_outreach_writer)
        drafted = preparer.prepare(state.get('opportunities') or [], state['profile'], state['context'], state['ledger'],
                                   self.settings)
        return {'drafts_written': drafted, 'draft_failures': list(preparer.failures)}

    def update_ledger(self, state):
        """'ledger': idempotent upsert of every opportunity into the ledger, then save it."""
        ledger = state['ledger']
        changes = Counter(ledger.upsert_opportunity(o) for o in state.get('opportunities') or [])
        ledger.save()
        return {'ledger_changes': dict(changes), 'ledger_counts': ledger.counts_by_status()}

    def monitor_placements(self, state):
        """'monitor': live re-check of every reported / verified placement, then save the ledger."""
        ledger = state['ledger']
        verifier = BacklinkVerifier(self.page_client, now=self.now)
        events = self.placement_monitor.run(ledger, verifier, state['profile'].domain, self.settings)
        ledger.save()
        return {'monitoring_events': events, 'ledger_counts': ledger.counts_by_status()}

    def measure_performance(self, state):
        """'measure': funnel, backlinks, GA4 referrals and Search Console windows."""
        measurement = self.performance_reporter.report(state['ledger'], state.get('opportunities') or [],
                                                       gsc=self.search_console, ga4=self.analytics)
        return {'measurement': measurement}

    def write_reports(self, state):
        """'write': write seo_reports/offpage/ (see OffPageReportWriter), including the DiscoveryContext's report of
        searches, unavailable sources and budgets used."""
        discovery = state['context'].discovery_report()
        state = {**state, 'discovery': discovery, 'generated_at': self.now()}
        written = self.report_writer.write(state['out_dir'], state)
        log('off-page: wrote ' + str(len(written['files'])) + ' files to ' + written['out_dir'])
        return {'discovery': discovery, 'generated_at': state['generated_at'], 'written': written}

    # ------------------------------------------------------------ graph
    def steps_in_graph_order(self):
        """(graph node name, step) for every node, in run order: the one place to add, remove or reorder a step.
        The node names are also WORKFLOW_NODES in off_page_seo_state.py."""
        return (('load', self.load_target_site),
                ('competitors', self.collect_competitors),
                ('discover', self.discover_opportunities),
                ('deduplicate', self.deduplicate_opportunities),
                ('evaluate', self.evaluate_opportunities),
                ('prioritize', self.prioritize_opportunities),
                ('outreach', self.prepare_outreach),
                ('ledger', self.update_ledger),
                ('monitor', self.monitor_placements),
                ('measure', self.measure_performance),
                ('write', self.write_reports))

    def build_graph(self):
        graph = StateGraph(OffPageSeoState)
        previous = START
        for node_name, step in self.steps_in_graph_order():
            # Every node runs inside a 'workflow_node' span of the agent run log ('offpage.load', 'offpage.discover').
            graph.add_node(node_name, logged_workflow_node('offpage', node_name, step))
            graph.add_edge(previous, node_name)
            previous = node_name
        graph.add_edge(previous, END)
        return graph.compile()

    def run(self, reports_dir, *, out_dir=None, site_url=None, competitors=None, strategies=None, ledger_path=None):
        out_dir = str(out_dir or default_out_dir(reports_dir))
        ledger_path = str(ledger_path or setting_text('SEO_OFFPAGE_LEDGER') or Path(out_dir) / 'ledger.json')
        begun = start('off-page SEO workflow')
        state = self.build_graph().invoke({'reports_dir': str(reports_dir), 'out_dir': out_dir, 'site_url': site_url,
                                           'cli_competitors': list(competitors or []), 'strategies': list(strategies or []),
                                           'ledger_path': ledger_path})
        done('off-page SEO workflow', begun)
        return {**state, 'out_dir': out_dir}

    def run_monitoring(self, reports_dir, *, out_dir=None, site_url=None, ledger_path=None):
        """Only load -> monitor -> measure, then rewrite monitoring.json + measurement.json (no discovery, no new
        drafts). This is the repeatable check to schedule (cron, CI or a scheduled agent)."""
        out_dir = str(out_dir or default_out_dir(reports_dir))
        state = {'reports_dir': str(reports_dir), 'out_dir': out_dir, 'site_url': site_url,
                 'ledger_path': str(ledger_path or setting_text('SEO_OFFPAGE_LEDGER') or Path(out_dir) / 'ledger.json')}
        for step in (self.load_target_site, self.monitor_placements, self.measure_performance):
            state.update(step(state))
        write_json(Path(out_dir) / 'monitoring.json', {'schema': OFFPAGE_REPORT_SCHEMA, 'events': state['monitoring_events']})
        write_json(Path(out_dir) / 'measurement.json', {'schema': OFFPAGE_REPORT_SCHEMA, **state['measurement']})
        return state
