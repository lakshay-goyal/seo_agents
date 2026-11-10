"""Pipeline step 3, codebase exploration: one LangGraph workflow that turns a checkout into the seo_reports/ JSON.

    START
      -> capture_snapshot              RepositorySnapshotTool + SourceIndex (one capture shared by every step)
      -> code_exploration              ProjectProfileCollector            (site inventory)
      -> routes                        RouteCollector                     (site inventory)
      -> page_inventory                PageInventoryCollector             (on-page)
      -> keywords                      SourceKeywordCandidatesCollector   (on-page)
      -> sitemap_robots                SitemapRobotsCollector             (technical)
      -> canonicals_redirects          CanonicalsRedirectsCollector       (technical)
      -> client_diagnostics            ClientRenderingHazardsCollector    (technical)
      -> rendering_strategy            RenderingStrategyCollector         (technical)
      -> performance_web_vitals        PerformanceAssetsCollector         (technical)
      -> https_security_headers        HttpsSecurityHeadersCollector      (technical)
      -> structured_data               StructuredDataCollector            (on-page)
      -> mobile_parity                 MobileParityCollector              (technical)
      -> hreflang_i18n                 HreflangI18nCollector              (technical)
      -> shareability_link_assets      ShareabilityLinkAssetsCollector    (off-page)
      -> brand_entity_signals          BrandEntitySignalsCollector        (off-page)
      -> local_business_presence       LocalBusinessPresenceCollector     (off-page)
      -> ai_search_readiness           AiSearchReadinessCollector         (technical)
      -> write_repo_context            RepoContextWriter -> seo_reports/repo_context.json
      -> build_site_model              SiteModelBuilder -> seo_reports/site_model/ + seo_reports/exploration/
                                       (its own LangGraph: site_model/site_model_workflow.py; LlmGapResolver calls models)
      -> run_deprecated_llm_category_extractors
                                       LlmCategoryExtractionWorkflow (DEPRECATED, opt-in: SEO_RUN_LLM_AGENTS=1)
      -> finish                        rewrite repo_context.json with the site-model / deprecated-extractor summaries
    END

The 17 collectors come from SeoSignalCollectorFactory (seo_signal_collectors/seo_signal_collector_factory.py), which
owns their run order; they never call a model. Their tools are listed in shared/config/agent_tool_registry.py. Each
file is written as soon as it exists, so a later failure keeps earlier outputs. A deprecated-extractor failure never
blocks the rest.

CLI (no clone, no PR): python -m seo_agents.codebase_exploration /path/to/site [--site-url URL] [--render] [--build]
"""

import os
from pathlib import Path
from typing import Annotated, Any, TypedDict

from langgraph.graph import END, START, StateGraph

from seo_agents.shared.errors.error_reporting import describe_error
from seo_agents.codebase_exploration.seo_signal_collectors.seo_signal_collector_factory import SeoSignalCollectorFactory
from seo_agents.codebase_exploration.exploration_report_writers.repo_context_writer import RepoContextWriter
from seo_agents.codebase_exploration.site_model.site_model_builder import SiteModelBuilder
from seo_agents.codebase_exploration.source_code_analysis.repository_snapshot.repository_snapshot import RepositorySnapshotTool
from seo_agents.codebase_exploration.source_code_analysis.repository_snapshot.source_index import SourceIndex
from seo_agents.shared.observability.workflow_node_logging import logged_workflow_node
from seo_agents.shared.workflow_support.langgraph_state_reducers import merge_dicts
from seo_agents.shared.workflow_support.report_safe_paths import path_for_report
from seo_agents.shared.workflow_support.step_logger import done, log, progress, start

DEFAULT_OUTPUT = 'seo_reports/repo_context.json'
DEFAULT_SITE_MODEL = 'seo_reports/site_model'


class CodebaseExplorationState(TypedDict, total=False):
    snapshot: dict
    index: Any
    results: Annotated[dict, merge_dicts]   # {collector name: result}
    repo_context: dict
    repo_context_path: Any
    site_model: Any
    site_model_dir: Any
    deprecated_extractor_state: dict


class SeoSignalCollectorNode:
    """LangGraph node that runs one SEO signal collector and stores its result under the collector's name."""

    def __init__(self, collector):
        self.collector = collector

    def __call__(self, state):
        results = state.get('results') or {}
        return {'results': {self.collector.name: run_seo_signal_collector(self.collector, state['index'], results)}}


def run_seo_signal_collector(collector, index, results):
    """Run one collector with the numbered progress line used in the run log ('agent 3: page_inventory').

    The log text keeps the word 'agent' (run-log contract); the collectors themselves never call a model."""
    with progress('agent ' + str(len(results) + 1) + ': ' + collector.name):
        return collector.run(index, results)


def run_seo_signal_collectors(index, collectors=None):
    """Run every SEO signal collector over one snapshot index, in run order. Returns {collector name: result}."""
    if collectors is None:
        collectors = SeoSignalCollectorFactory().create_all_in_run_order()
    results = {}
    for collector in collectors:
        results[collector.name] = run_seo_signal_collector(collector, index, results)
    return results


class CodebaseExplorationWorkflow:
    """Explore one checkout: SEO signal collectors -> repo_context.json -> site model -> optional deprecated extractors.

    output_path     repo_context.json path (default `<repo>/seo_reports/repo_context.json`; False skips writing)
    site_model_dir  site model directory (default `<repo>/seo_reports/site_model`)
    site_url / render / build   runtime lenses (see `site_model_builder.explore_site`); env SEO_SITE_URL/SEO_RENDER/SEO_BUILD
    run_llm_category_extractors  also run the 7 deprecated LLM category extractors (default: env SEO_RUN_LLM_AGENTS,
                    else off)
    include_content 'none' (references + hashes), 'referenced' or 'all' for repo_context.json
    collector_factory  builds the SEO signal collectors in run order (default: SeoSignalCollectorFactory())
    snapshot_tool / repo_context_writer / site_model_builder  the collaborators of the snapshot, repo_context.json and
                    site-model nodes (defaults: RepositorySnapshotTool(), RepoContextWriter(), SiteModelBuilder())
    element_index_builder  builds the element index for the deprecated extractors when the site model did not keep
                    one (default: ElementIndexBuilder(), created only when needed)
    """

    def __init__(self, github_url=None, repo_path=None, *, output_path=None, run_llm_category_extractors=None,
                 include_content='none', site_url=None, render=None, build=None, site_model=True, site_model_dir=None,
                 collector_factory=None, snapshot_tool=None, repo_context_writer=None, site_model_builder=None,
                 element_index_builder=None):
        self.github_url, self.repo_path = github_url, repo_path
        self.root = Path(repo_path or Path.cwd())
        self.output_path, self.include_content = output_path, include_content
        self.run_llm_category_extractors = run_llm_category_extractors
        self.site_url, self.render, self.build = site_url, render, build
        self.site_model, self.site_model_dir = site_model, site_model_dir
        self.seo_signal_collectors = (collector_factory or SeoSignalCollectorFactory()).create_all_in_run_order()
        self.snapshot_tool = snapshot_tool or RepositorySnapshotTool()
        self.repo_context_writer = repo_context_writer or RepoContextWriter()
        self.site_model_builder = site_model_builder or SiteModelBuilder()
        self.element_index_builder = element_index_builder

    # ------------------------------------------------------------ graph
    def build_graph(self):
        graph = StateGraph(CodebaseExplorationState)
        # (graph node name, the node's key in AGENT_TOOLS of shared/config/agent_tool_registry.py, the node)
        steps = [('capture_snapshot', 'codebase_exploration.repository_snapshot', self.capture_snapshot)]
        steps += [(collector.name, collector.name, SeoSignalCollectorNode(collector))
                  for collector in self.seo_signal_collectors]
        steps += [('write_repo_context', 'codebase_exploration.repo_context', self.write_repo_context),
                  ('build_site_model', 'codebase_exploration.site_model', self.build_site_model),
                  ('run_deprecated_llm_category_extractors', 'codebase_exploration.deprecated_llm_category_extractors',
                   self.run_deprecated_llm_category_extractors),
                  ('finish', 'codebase_exploration.repo_context', self.finish)]   # rewrites repo_context.json
        previous = START
        for name, agent_key, node in steps:
            # Every node runs inside a 'workflow_node' span of the agent run log.
            graph.add_node(name, logged_workflow_node('codebase_exploration', name, node, agent_key=agent_key))
            graph.add_edge(previous, name)
            previous = name
        graph.add_edge(previous, END)
        return graph.compile()

    def run(self):
        """Returns the deprecated-extractor state (if any) plus `repo_context`, `repo_context_path`, `site_model`,
        `site_model_dir`."""
        label = "repo analysis: " + (self.github_url or str(self.repo_path or Path.cwd()))
        begun = start(label)
        final = self.build_graph().invoke({}, config={'recursion_limit': 2 * len(self.seo_signal_collectors) + 20})
        state = dict(final.get('deprecated_extractor_state') or {})
        state['repo_context'] = final['repo_context']
        state['repo_context_path'] = final.get('repo_context_path')
        state['site_model'] = final.get('site_model')
        state['site_model_dir'] = final.get('site_model_dir')
        done(label, begun)
        return state

    # ------------------------------------------------------------ nodes
    def capture_snapshot(self, state):
        with progress('repository snapshot (single capture shared by every stage)'):
            snapshot = self.snapshot_tool.capture(self.root)
            index = SourceIndex(snapshot)
        return {'snapshot': snapshot, 'index': index, 'results': {}}

    def write_repo_context(self, state):
        writer = self.repo_context_writer
        context = writer.build(state['index'], state['results'], repo_path=self.root, github_url=self.github_url,
                               include_content=self.include_content)
        path = None
        if self.output_path is not False:
            path = writer.write(context, self.output_path or self.root / DEFAULT_OUTPUT)
        return {'repo_context': context, 'repo_context_path': path}

    def build_site_model(self, state):
        if not self.site_model:
            return {'site_model': None, 'site_model_dir': None}
        model_dir = Path(self.site_model_dir or self.root / DEFAULT_SITE_MODEL)
        writes = self.output_path is not False or self.site_model_dir
        model = self.site_model_builder.build(self.root, site_url=self.site_url, render=self.render, build=self.build,
                                              snapshot=state['snapshot'], deterministic=state['results'],
                                              output_dir=model_dir if writes else None)
        # Written into repo_context.json, so relative to the repository; the real path travels in site_model_dir.
        state['repo_context']['site_model'] = {'directory': path_for_report(model_dir, self.root),
                                               'pages': len(model['pages']),
                                               'framework': model['site']['framework']['primary'],
                                               'note': 'Page-centric model: index.json, site.json, pages/<id>.json.'}
        return {'site_model': model, 'site_model_dir': str(model_dir) if writes else None,
                'repo_context': state['repo_context']}

    def run_deprecated_llm_category_extractors(self, state):
        run_extractors = self.run_llm_category_extractors
        if run_extractors is None:
            run_extractors = os.getenv('SEO_RUN_LLM_AGENTS', '0') == '1'
        if not run_extractors:
            return {'deprecated_extractor_state': {}}
        context, model, snapshot = state['repo_context'], state.get('site_model'), state['snapshot']
        try:
            element_index = (model or {}).get('_element_index')
            if element_index is None and model is not None:
                element_index = self._element_index_builder().build(snapshot)
            extractor_state = run_deprecated_llm_category_extractors(repo_path=self.repo_path, snapshot=snapshot,
                                                                     element_index=element_index,
                                                                     routes=state['results'].get('routes'))
            artifacts = extractor_state.get("artifacts") or {}
            log("LLM agent reports in memory: " + str(sorted(artifacts)))
            context['llm_agent_reports'] = {'categories': sorted(artifacts), 'status': 'completed',
                                            'note': 'Deprecated legacy reports, published separately under seo_reports/onpage/.'}
        except Exception as error:  # noqa: BLE001 - deprecated extractors must never block the site model / repo context
            log('legacy LLM agents failed (site model and repo_context.json are kept): ' + describe_error(error, 300))
            failed = getattr(error, 'checkpoint', None) or {}
            extractor_state = {}
            context['llm_agent_reports'] = {'status': 'failed', 'error': describe_error(error, 500),
                                            'completed_categories': sorted((failed.get('artifacts') or {}))}
        return {'deprecated_extractor_state': extractor_state, 'repo_context': context}

    def _element_index_builder(self):
        """The injected element index builder, else a new ElementIndexBuilder (imported only when needed)."""
        if self.element_index_builder is not None:
            return self.element_index_builder
        from seo_agents.codebase_exploration.source_code_analysis.source_parsing.element_index.element_index_builder import ElementIndexBuilder
        return ElementIndexBuilder()

    def finish(self, state):
        if state.get('repo_context_path'):
            self.repo_context_writer.write(state['repo_context'], state['repo_context_path'])
        model = state.get('site_model')
        if isinstance(model, dict):
            model.pop('_element_index', None)
        return {'repo_context_path': str(state['repo_context_path']) if state.get('repo_context_path') else None}


def run_deprecated_llm_category_extractors(repo_path=None, *, snapshot=None, element_index=None, routes=None):
    """The seven deprecated LLM category extractors (llm_category_extraction_workflow.py), reusing the single snapshot."""
    from seo_agents.codebase_exploration.deprecated_llm_category_extractors.llm_category_extraction_workflow import LlmCategoryExtractionWorkflow
    from seo_agents.codebase_exploration.deprecated_llm_category_extractors.source_context import SourceContextBuilder

    context = SourceContextBuilder().build(snapshot) if snapshot is not None else None
    return LlmCategoryExtractionWorkflow().run(repo_path, snapshot=snapshot, context=context,
                                               element_index=element_index, routes=routes)


def run_codebase_exploration(github_url=None, repo_path=None, *, output_path=None, run_llm_category_extractors=None,
                             include_content='none', site_url=None, render=None, build=None, site_model=True,
                             site_model_dir=None):
    """Explore the whole codebase and write the SEO context JSON plus the page-centric site model.

    Function form of `CodebaseExplorationWorkflow(...).run()`; see that class for the options.
    """
    return CodebaseExplorationWorkflow(github_url, repo_path, output_path=output_path,
                                       run_llm_category_extractors=run_llm_category_extractors,
                                       include_content=include_content, site_url=site_url, render=render, build=build,
                                       site_model=site_model, site_model_dir=site_model_dir).run()
