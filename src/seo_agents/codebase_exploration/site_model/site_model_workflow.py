"""SiteModelWorkflow: the site-model LangGraph (doc §11) wired from the stages in site_model_stages/.

Map-reduce fan-out with `Send`:

  acquire -> build_serve -> url_manifest -+-> measure_page (Send per URL) -> discover -+-> measure_page (next crawl wave)
                                          |                                           +-> attribute
                                          +-> attribute (source-only)
  attribute -+-> gap_worker (Send per task) -> assemble -> END
             +-> assemble (no gaps / no model)

    AcquireStage        RepositorySnapshotTool, FrameworkDetector, ElementIndexBuilder, RouteDiscoveryTool,
                        FrameworkRouteAdapters (+ LlmGapResolver.learn_route_adapter for unknown stacks)
    BuildServeStage     SiteBuilderAndServer, UrlManifestBuilder, PageRenderer
    UrlManifestStage    UrlManifestBuilder
    MeasurePageStage    PageRenderer
    CrawlDiscoveryStage (pure Python)
    AttributionStage    UrlManifestBuilder, SourceLens, ServedValueAttributor, Lighthouse / link checks / probes, LlmGapResolver.build_tasks
    LlmGapResolutionStage  LlmGapResolver.solve   (graph node 'gap_worker')
    AssembleStage       LlmGapResolver.apply, site_model_assembly/ helpers, site_facts_and_planning_index.site_facts /
                        planning_index, site_model_writer, ExplorationWriter

This module holds only the graph: the Send routers (fan_out_measure, fan_out_gaps), the per-node timer, the edges,
concurrency and opt-in checkpointing. One LlmGapResolver instance is shared by every stage that needs it:
SiteModelStageFactory(gap_resolver) builds the stages around it and `SiteModelWorkflow(config, gap_resolver=...)`
lets a caller inject its own. Every deterministic tool of a stage is a constructor parameter too (default created on
use); `SiteModelStageFactory(stage_collaborators={'acquire': {'snapshot_tool': ...}})` passes them in.
"""

from __future__ import annotations

import os

from langgraph.graph import END, START, StateGraph
from langgraph.types import Send

from seo_agents.codebase_exploration.site_model.site_model_stages.crawl_discovery_stage import MAX_WAVES
from seo_agents.codebase_exploration.site_model.site_model_stages.site_model_stage_factory import SiteModelStageFactory
from seo_agents.codebase_exploration.site_model.site_model_stages.site_model_state import SiteModelState
from seo_agents.shared.observability.workflow_node_logging import logged_workflow_node
from seo_agents.shared.workflow_support.step_logger import log


def fan_out_measure(state):
    """Router after url_manifest / discover: one Send('measure_page') per frontier URL, else 'attribute'."""
    frontier = state.get('frontier') or []
    if not frontier:
        return 'attribute'
    config = state['config']
    return [Send('measure_page', {'path': path, 'level': level, 'url': url, 'base_url': state['base_url'],
                                  'own_hosts': state.get('own_hosts', []), 'render': config['render'],
                                  'timeout': config['timeout']}) for path, level, url in frontier]


def fan_out_gaps(state):
    """Router after attribute: one Send('gap_worker') per gap task, else 'assemble'."""
    tasks = state.get('tasks') or []
    if not tasks:
        return 'assemble'  # edge case from the doc: no gaps -> straight to assemble
    family = state['fingerprint'].get('family')
    return [Send('gap_worker', {'task': task, 'family': family, 'index': position}) for position, task in enumerate(tasks)]


def timed(name, node):
    """Wrap a stage so its wall time is added to config['_timings'][name] (written to site.json)."""
    import time

    def run(state):
        begun = time.perf_counter()
        try:
            return node(state)
        finally:
            config = state.get('config') if isinstance(state, dict) and 'config' in state else None
            if config is not None:
                timings = config.setdefault('_timings', {})
                timings[name] = round(timings.get(name, 0) + time.perf_counter() - begun, 3)
    run.__name__ = name
    return run


def build_site_graph(checkpointer=None, stages=None):
    """acquire -> build_serve -> url_manifest -(Send)-> measure_page <-> discover -> attribute -(Send)-> gap_worker -> assemble.

    stages: the stage objects in run order (default: a fresh SiteModelStageFactory().create_all_in_run_order())."""
    if stages is None:
        stages = SiteModelStageFactory().create_all_in_run_order()
    graph = StateGraph(SiteModelState)
    for stage in stages:
        # timed() adds the stage's wall time to site.json; logged_workflow_node() records it as a 'workflow_node' span.
        graph.add_node(stage.name, logged_workflow_node('site_model', stage.name, timed(stage.name, stage)))
    graph.add_edge(START, 'acquire')
    graph.add_edge('acquire', 'build_serve')
    graph.add_edge('build_serve', 'url_manifest')
    graph.add_conditional_edges('url_manifest', fan_out_measure, ['measure_page', 'attribute'])
    graph.add_edge('measure_page', 'discover')
    graph.add_conditional_edges('discover', fan_out_measure, ['measure_page', 'attribute'])
    graph.add_conditional_edges('attribute', fan_out_gaps, ['gap_worker', 'assemble'])
    graph.add_edge('gap_worker', 'assemble')
    graph.add_edge('assemble', END)
    return graph.compile(checkpointer=checkpointer) if checkpointer is not None else graph.compile()


def graph_concurrency(config):
    """SEO_MEASURE_WORKERS (or an explicit `workers`) caps concurrency, up or down; otherwise the larger of
    the measure default and SEO_GAP_CONCURRENCY. Each concurrent URL launches its own browser."""
    if config.get('workers_explicit') or os.getenv('SEO_MEASURE_WORKERS'):
        return max(1, int(config.get('workers') or os.getenv('SEO_MEASURE_WORKERS') or 4))
    return max(config.get('workers') or 4, int(os.getenv('SEO_GAP_CONCURRENCY', '6')))


def checkpointer_from_env():
    """Opt-in resume: SEO_CHECKPOINT=/path/to/checkpoints.sqlite (needs langgraph-checkpoint-sqlite)."""
    path = os.getenv('SEO_CHECKPOINT')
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


def run_site_graph(config, snapshot=None, stages=None):
    """Run the compiled graph once; close every served site and the checkpoint connection; return the model.

    stages: the stage objects in run order (default: one fresh set from SiteModelStageFactory, shared by both
    compile attempts)."""
    if stages is None:
        stages = SiteModelStageFactory().create_all_in_run_order()
    concurrency = graph_concurrency(config)
    state = {'config': config}
    if snapshot is not None:
        state['snapshot'] = snapshot
    checkpointer, connection = checkpointer_from_env()
    run_config = {'max_concurrency': concurrency, 'recursion_limit': 2 * MAX_WAVES + 30}
    if checkpointer is not None:
        run_config['configurable'] = {'thread_id': os.getenv('SEO_CHECKPOINT_THREAD') or str(config.get('root'))}
    try:
        try:
            result = build_site_graph(checkpointer, stages).invoke(state, config=run_config)
        except (TypeError, ValueError) as error:
            if checkpointer is None or 'serializ' not in str(error).lower():
                raise
            log('checkpoint serialisation failed; re-running without resume')
            run_config.pop('configurable', None)
            result = build_site_graph(stages=stages).invoke(state, config=run_config)
    finally:
        for served in config.pop('_served', []):
            served.close()
        if connection is not None:
            connection.close()
    return result['model']


class SiteModelWorkflow:
    """The site-model LangGraph: `SiteModelWorkflow(config).run(snapshot)` -> {'index', 'site', 'pages'}.

    Stages (one class each in site_model_stages/, built by SiteModelStageFactory): AcquireStage, BuildServeStage,
    UrlManifestStage, MeasurePageStage, CrawlDiscoveryStage, AttributionStage, LlmGapResolutionStage, AssembleStage.
    Tools per stage: shared/config/agent_tool_registry.py.
    """

    def __init__(self, config, gap_resolver=None, stage_factory=None):
        """stage_factory builds the stages in run order (default: SiteModelStageFactory(gap_resolver))."""
        self.config = config
        self.stages = (stage_factory or SiteModelStageFactory(gap_resolver)).create_all_in_run_order()

    def run(self, snapshot=None):
        return run_site_graph(self.config, snapshot=snapshot, stages=self.stages)
