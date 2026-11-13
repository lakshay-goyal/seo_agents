"""SiteModelWorkflow: explore one repository snapshot with these settings and this model provider -> the site model.

`SiteModelWorkflow(config, model_factory=None).run(snapshot)` returns {'index', 'site', 'pages'}. Every node and edge of
the site-model LangGraph (doc §11) is declared in `build_graph`, with map-reduce fan-out through `Send`:

  acquire -> build_serve -> url_manifest -+-> measure_page (Send per URL) -> discover -+-> measure_page (next crawl wave)
                                          |                                           +-> attribute
                                          +-> attribute (source-only)
  attribute -+-> gap_worker (Send per gap task) -> assemble -> END
             +-> assemble (no gaps / no model)

    acquire       AcquireStage         RepositorySnapshotTool, FrameworkDetector, ElementIndexBuilder, RouteDiscoveryTool,
                                       FrameworkRouteAdapters (+ LlmGapResolver.learn_route_adapter for unknown stacks)
    build_serve   BuildServeStage      SiteBuilderAndServer, UrlManifestBuilder, PageRenderer
    url_manifest  UrlManifestStage     UrlManifestBuilder
    measure_page  MeasurePageStage     PageRenderer
    discover      CrawlDiscoveryStage  (pure Python)
    attribute     AttributionStage     UrlManifestBuilder, SourceLens, ServedValueAttributor, Lighthouse / link checks /
                                       probes, LlmGapResolver.build_tasks
    gap_worker    resolve_gap_work_item  LlmGapResolver.resolve_work_item (the only model calls)
    assemble      AssembleStage        LlmGapResolver.apply_resolutions / report, site_model_assembly/ helpers,
                                       site_model_writer, ExplorationWriter

One LlmGapResolver, built with the model provider, owns the whole gap protocol (tasks, work items, answers, order).
The workflow owns the run's resources: every site BuildServeStage serves is closed exactly once when the run ends
(even when a node fails), and so is the opt-in checkpoint connection (SEO_CHECKPOINT).
"""

from __future__ import annotations

import time

from langgraph.graph import END, START, StateGraph
from langgraph.types import Send

from seo_agents.codebase_exploration.llm_gap_resolution.llm_gap_resolver import LlmGapResolver
from seo_agents.codebase_exploration.site_model.site_model_stages.acquire_stage import AcquireStage
from seo_agents.codebase_exploration.site_model.site_model_stages.assemble_stage import AssembleStage
from seo_agents.codebase_exploration.site_model.site_model_stages.attribution_stage import AttributionStage
from seo_agents.codebase_exploration.site_model.site_model_stages.build_serve_stage import BuildServeStage
from seo_agents.codebase_exploration.site_model.site_model_stages.crawl_discovery_stage import MAX_WAVES, CrawlDiscoveryStage
from seo_agents.codebase_exploration.site_model.site_model_stages.measure_page_stage import MeasurePageStage
from seo_agents.codebase_exploration.site_model.site_model_stages.site_model_state import SiteModelState
from seo_agents.codebase_exploration.site_model.site_model_stages.url_manifest_stage import UrlManifestStage
from seo_agents.shared.observability.workflow_node_logging import logged_workflow_node
from seo_agents.shared.workflow_support.step_logger import log
from seo_agents.utils.config import setting_int, setting_text


def fan_out_measure(state):
    """Router after url_manifest / discover: one Send('measure_page') per frontier URL, else 'attribute'."""
    frontier = state.get('frontier') or []
    if not frontier:
        return 'attribute'
    config = state['config']
    return [Send('measure_page', {'path': path, 'level': level, 'url': url, 'base_url': state['base_url'],
                                  'own_hosts': state.get('own_hosts', []), 'render': config['render'],
                                  'timeout': config['timeout']}) for path, level, url in frontier]


def timed(name, node, timings):
    """Wrap a node so its wall time is added to timings[name] (copied into site.json by the assemble node)."""

    def run(state):
        begun = time.perf_counter()
        try:
            return node(state)
        finally:
            timings[name] = round(timings.get(name, 0) + time.perf_counter() - begun, 3)
    run.__name__ = name
    return run


def graph_concurrency(config):
    """SEO_MEASURE_WORKERS (or an explicit `workers`) caps concurrency, up or down; otherwise the larger of
    the measure default and SEO_GAP_CONCURRENCY. Each concurrent URL launches its own browser."""
    if config.get('workers_explicit') or setting_text('SEO_MEASURE_WORKERS'):
        return max(1, int(config.get('workers') or setting_text('SEO_MEASURE_WORKERS') or 4))
    return max(config.get('workers') or 4, setting_int('SEO_GAP_CONCURRENCY'))


def checkpointer_from_env():
    """Opt-in resume: SEO_CHECKPOINT=/path/to/checkpoints.sqlite (needs langgraph-checkpoint-sqlite)."""
    path = setting_text('SEO_CHECKPOINT')
    if not path:
        return None, None
    try:
        import sqlite3
        from langgraph.checkpoint.sqlite import SqliteSaver
        try:
            from langgraph.checkpoint.serde.jsonplus import JsonPlusSerializer
            serde = JsonPlusSerializer(pickle_fallback=True)
        except (ImportError, TypeError):
            serde = None
        connection = sqlite3.connect(path, check_same_thread=False)
        saver = SqliteSaver(connection, serde=serde) if serde else SqliteSaver(connection)
        return saver, connection
    except Exception as error:  # noqa: BLE001 - checkpointing is optional; never fail the run over it
        log('checkpointing unavailable (' + type(error).__name__ + '); running without resume')
        return None, None


class SiteModelWorkflow:
    """The site-model LangGraph: `SiteModelWorkflow(config, model_factory).run(snapshot)` -> {'index', 'site', 'pages'}.

    config         the settings dict from site_model_settings.resolve_site_model_settings()
    model_factory  the model provider of every gap task and learned route adapter (default: the OpenRouter models)
    Tools per node: shared/config/agent_tool_registry.py ('site_model.<node name>').
    """

    def __init__(self, config, model_factory=None):
        self.config = config
        self.gap_resolver = LlmGapResolver(model_factory)

    def build_graph(self, checkpointer=None, served_sites=None, timings=None):
        """The compiled graph: every node and edge of one run.

        served_sites  list the build_serve node appends each served site to (the caller closes them)
        timings       {node name: seconds} the timed nodes add to; the assemble node writes it to site.json"""
        served_sites = [] if served_sites is None else served_sites
        timings = {} if timings is None else timings
        # (node name, node, timed?): a per-item node reached through Send (measure_page, gap_worker) is not timed.
        nodes = (('acquire', AcquireStage(self.gap_resolver), True),
                 ('build_serve', BuildServeStage(served_sites), True),
                 ('url_manifest', UrlManifestStage(), True),
                 ('measure_page', MeasurePageStage(), False),
                 ('discover', CrawlDiscoveryStage(), True),
                 ('attribute', AttributionStage(self.gap_resolver), True),
                 ('gap_worker', self.resolve_gap_work_item, False),
                 ('assemble', AssembleStage(self.gap_resolver, timings), True))
        graph = StateGraph(SiteModelState)
        for name, node, is_timed in nodes:
            # logged_workflow_node() records each node run as a 'workflow_node' span of the agent run log.
            graph.add_node(name, logged_workflow_node('site_model', name, timed(name, node, timings) if is_timed else node))
        graph.add_edge(START, 'acquire')
        graph.add_edge('acquire', 'build_serve')
        graph.add_edge('build_serve', 'url_manifest')
        graph.add_conditional_edges('url_manifest', fan_out_measure, ['measure_page', 'attribute'])
        graph.add_edge('measure_page', 'discover')
        graph.add_conditional_edges('discover', fan_out_measure, ['measure_page', 'attribute'])
        graph.add_conditional_edges('attribute', self.fan_out_gaps, ['gap_worker', 'assemble'])
        graph.add_edge('gap_worker', 'assemble')
        graph.add_edge('assemble', END)
        return graph.compile(checkpointer=checkpointer) if checkpointer is not None else graph.compile()

    def fan_out_gaps(self, state):
        """Router after attribute: one Send('gap_worker') per gap task, else 'assemble' (no gaps, or no model)."""
        work_items = self.gap_resolver.work_items(state.get('tasks') or [], state['fingerprint'].get('family'))
        return [Send('gap_worker', item) for item in work_items] or 'assemble'

    def resolve_gap_work_item(self, item):
        """Node 'gap_worker' (one per gap task): the validated model answer, merged into state['resolutions']."""
        return {'resolutions': [self.gap_resolver.resolve_work_item(item)]}

    def run(self, snapshot=None):
        """Run the graph once (snapshot: an already captured repository snapshot) and return the site model.
        Every served site and the checkpoint connection are closed when the run ends, also after a failure."""
        state = {'config': self.config}
        if snapshot is not None:
            state['snapshot'] = snapshot
        run_config = {'max_concurrency': graph_concurrency(self.config), 'recursion_limit': 2 * MAX_WAVES + 30}
        served_sites, timings = [], {}
        checkpointer, connection = checkpointer_from_env()
        if checkpointer is not None:
            run_config['configurable'] = {'thread_id': setting_text('SEO_CHECKPOINT_THREAD') or str(self.config.get('root'))}
        try:
            try:
                result = self.build_graph(checkpointer, served_sites, timings).invoke(state, config=run_config)
            except (TypeError, ValueError) as error:
                if checkpointer is None or 'serializ' not in str(error).lower():
                    raise
                log('checkpoint serialisation failed; re-running without resume')
                run_config.pop('configurable', None)
                result = self.build_graph(None, served_sites, timings).invoke(state, config=run_config)
        finally:
            for served in served_sites:
                served.close()
            if connection is not None:
                connection.close()
        return result['model']
