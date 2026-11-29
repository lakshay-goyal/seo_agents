"""Step 5 of the pipeline: the LangGraph workflow that runs every on-page, technical and quality-assurance SEO check.

Checks run one at a time (pages in parallel inside a check); the order comes from SeoCheckFactory.

    START
      -> load              ExplorationReportsLoader + PageContextBuilder (reads only seo_reports/ JSON, incl. the optional
                           keywords/keyword_map.json from keyword research -> ctx['keyword_plan'])
      -> competitors       CompetitorResearch: fetch the pages that rank for each page's keywords (robots-aware, cached),
                           extract their structure, find shared patterns -> ctx['competitor_insights'] (page_plan,
                           content_quality read it). The only step of this stage that reads the web (never the client source).
      -> intent            SearchIntentCheck              (on-page, model, small)
      -> keyword_plan      KeywordPlacementCheck          (on-page)
      -> page_plan         PagePlanCheck                  (on-page, model, mid)
      -> media_links       ImageAltAndInternalLinksCheck  (on-page, model, small)
      -> advice            EeatAdviceCheck                (on-page, model, small, optional)
      -> media_technical   MediaTechnicalCheck            (technical)
      -> accessibility     LinkAccessibilityCheck         (on-page)
      -> technical         PageTechnicalBasicsCheck       (technical)
      -> structured_data   StructuredDataCheck            (technical)
      -> social_meta       SocialMetaCheck                (on-page)
      -> fact_check        FactCheckFreshnessCheck        (quality assurance)
      -> head_hygiene      HeadHygieneCheck               (on-page)
      -> heading_structure HeadingStructureCheck          (on-page)
      -> content_quality   ContentQualityCheck            (on-page)
      -> link_hygiene      LinkHygieneCheck               (technical)
      -> indexability      IndexabilityCheck              (technical)
      -> hreflang_i18n     HreflangI18nCheck              (technical)
      -> security          SecurityCheck                  (technical)
      -> performance       PerformanceCheck               (technical)
      -> crawlability      CrawlabilityCheck              (technical)
      -> qa                QaConsolidationCheck           (quality assurance: scope gate, dedup, the before/after checklist)
      -> site              SiteWideChangeBuilder, then page_change_proposals.mark_changes_duplicating_other_pages
                           (a planned title / description / H1 another page also plans -> needs_input in that QA result)
      -> articles          ArticleGenerationPipeline: plan new blog articles from user questions / content gaps / PAA /
                           competitor sub-topics, research each against its live SERP, write + validate + fact-check
                           (model, mid)
      -> write             OnpageReportWriter -> seo_reports/onpage/ (incl. competitors/ and articles/)
    END

The nodes are built in that order by SeoOptimizationNodeFactory (NODES_IN_GRAPH_ORDER, below the node classes).
The check order is CHECK_RUN_ORDER in seo_check_framework/seo_check_factory.py. A failed check is recorded with its
validator errors; later checks that depend on it are skipped for that page, others still run.
Model tiers: shared/config/llm_model_settings.py; tools: shared/config/agent_tool_registry.py.
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import date
from pathlib import Path
import traceback
from typing import Annotated, TypedDict

from langgraph.graph import END, START, StateGraph

from seo_agents.shared.errors.error_reporting import describe_error
from seo_agents.shared.observability.workflow_node_logging import logged_workflow_node
from seo_agents.shared.workflow_support.langgraph_state_reducers import merge_page_results
from seo_agents.shared.workflow_support.report_safe_paths import path_for_report
from seo_agents.shared.workflow_support.step_logger import done, log, start
from seo_agents.utils.config import setting_int
from seo_agents.seo_optimization.seo_check_framework.base_seo_check import check_result
from seo_agents.seo_optimization.seo_check_framework.seo_check_factory import SeoCheckFactory
from seo_agents.seo_optimization.new_article_generation.competitor_research import CompetitorResearch, page_insights
from seo_agents.seo_optimization.new_article_generation.article_generation_pipeline import ArticleGenerationPipeline, market_of
from seo_agents.seo_optimization.optimization_report_output.onpage_report_writer import OnpageReportWriter
from seo_agents.seo_optimization.change_proposals.page_change_proposals import mark_changes_duplicating_other_pages
from seo_agents.seo_optimization.change_proposals.site_wide_change_builder import SiteWideChangeBuilder
from seo_agents.seo_optimization.seo_check_framework.page_context import PageContext
from seo_agents.exploration_report_reader.page_context_builder import PageContextBuilder
from seo_agents.exploration_report_reader.exploration_reports_loader import ExplorationReportsLoader
from seo_agents.exploration_report_reader.page_selection import select_page_ids
from seo_agents.seo_optimization.llm_content_writer.content_writer import ContentWriter, WriterFailed


class SeoOptimizationState(TypedDict, total=False):
    reports_dir: str
    out_dir: str
    site_url: str
    run_date: str
    only_pages: list
    reports_meta: dict
    contexts: dict
    results: Annotated[dict, merge_page_results]
    site: dict
    competitors: dict
    articles: dict
    written: dict


# ---------------------------------------------------------------- graph nodes
class LoadReportsNode:
    """Node: load the exploration JSON and build one page context per selected page (SEO_ONPAGE_MAX_PAGES)."""

    name = 'load'

    def __init__(self, reports_loader=None, page_context_builder=None, max_pages=None):
        self.reports_loader = reports_loader or ExplorationReportsLoader()
        self.page_context_builder = page_context_builder or PageContextBuilder()
        self.max_pages = max_pages if max_pages is not None else setting_int('SEO_ONPAGE_MAX_PAGES')

    def __call__(self, state):
        begun = start('onpage: load exploration JSON')
        loader = self.reports_loader
        reports = loader.load(state['reports_dir'])
        origin = loader.site_origin(reports, state.get('site_url'))
        run_date = state.get('run_date') or date.today().isoformat()
        limit = self.max_pages
        only = set(state.get('only_pages') or [])
        ids = select_page_ids(reports, only, limit)
        builder = self.page_context_builder
        contexts = {pid: builder.build(reports, pid, origin=origin, run_date=run_date, site_url=state.get('site_url')) for pid in ids}
        # exactly one selected page emits site-wide advice: the home page when selected, else the first selected page
        owner = next((pid for pid in ids if contexts[pid].get('is_home')), ids[0] if ids else None)
        for pid, ctx in contexts.items():
            ctx['site_items_owner'] = pid == owner
        log(f'onpage: {len(contexts)} pages selected (origin={origin})')
        done('onpage: load exploration JSON', begun)
        # `meta` is written into onpage/index.json (`source`): locations are relative to the repository checkout.
        repository_dir = Path(reports.root).parent
        meta = {'site_model_dir': path_for_report(reports.site_model_dir, repository_dir),
                'schema': reports.index.get('schema'),
                'snapshot_sha256': (reports.index.get('repo') or {}).get('snapshot_sha256'),
                'framework': (reports.index.get('repo') or {}).get('framework'), 'origin': origin,
                'keyword_map': {'path': path_for_report(reports.keyword_map.get('path'), repository_dir),
                                **{k: reports.keyword_map.get(k) for k in ('schema', 'generated_at', 'market')}}
                if reports.keyword_map else None,
                'keyword_plans_used': sum(1 for c in contexts.values() if c.get('keyword_plan')),
                'business': (reports.keyword_map or {}).get('business')}
        return {'contexts': contexts, 'run_date': run_date, 'reports_meta': meta,
                'out_dir': state.get('out_dir') or str(reports.root / 'onpage')}


class SeoCheckNode:
    """Node: run one SEO check for every selected page (SEO_ONPAGE_CONCURRENCY pages at a time)."""

    def __init__(self, check, writer, concurrency=None):
        self.check, self.writer = check, writer
        self.name = check.name
        self.concurrency = concurrency if concurrency is not None else setting_int('SEO_ONPAGE_CONCURRENCY')

    def run_page(self, page_id, contexts, results):
        name = self.name
        prior = results.get(page_id, {})
        blocked = [d for d in self.check.depends_on if (prior.get(d) or {}).get('status') != 'done']
        if blocked:
            return page_id, check_result('skipped', data={'reason': 'depends on failed/skipped: ' + ', '.join(blocked)})
        try:
            return page_id, self.check.run(contexts[page_id], prior, self.writer)
        except WriterFailed as error:
            return page_id, check_result('failed', errors=error.errors)
        except Exception as error:  # noqa: BLE001 - one page/check must not stop the workflow
            log(f'onpage {name} {page_id}: {describe_error(error)}')
            return page_id, check_result('failed', errors=[describe_error(error, 300),
                                                     traceback.format_exc(limit=3)[-600:]])

    def __call__(self, state):
        name = self.name
        begun = start('onpage check: ' + name)
        contexts, results = state['contexts'], state.get('results') or {}
        workers = max(1, self.concurrency)
        with ThreadPoolExecutor(max_workers=workers) as pool:
            outcomes = dict(pool.map(lambda page_id: self.run_page(page_id, contexts, results), list(contexts)))
        counts = {}
        for res in outcomes.values():
            counts[res['status']] = counts.get(res['status'], 0) + 1
        log(f'onpage check {name}: ' + ', '.join(f'{k}={v}' for k, v in sorted(counts.items())))
        done('onpage check: ' + name, begun)
        return {'results': {pid: {name: res} for pid, res in outcomes.items()}}


class CompetitorResearchNode:
    """Node: per page, fetch + analyze the competitor pages that rank for its keywords -> ctx['competitor_insights']."""

    name = 'competitors'

    def __init__(self, research, concurrency=None):
        self.research = research
        self.concurrency = concurrency if concurrency is not None else setting_int('SEO_ONPAGE_CONCURRENCY')

    def __call__(self, state):
        begun = start('onpage: competitor content research')
        contexts = dict(state['contexts'])
        market = market_of(state.get('reports_meta'))
        self.research.run_date = state.get('run_date')
        workers = max(1, self.concurrency)

        def research_one_page(pid):
            try:
                return pid, self.research.for_page(contexts[pid], market), None
            except Exception as error:  # noqa: BLE001 - research is optional input for the checks
                return pid, None, describe_error(error, 200)

        with ThreadPoolExecutor(max_workers=workers) as pool:
            outcomes = list(pool.map(research_one_page, list(contexts)))
        by_page = {}
        for pid, found, error in outcomes:
            contexts[pid] = {**contexts[pid], 'competitor_insights': page_insights(found)}
            by_page[pid] = {'url': contexts[pid]['url'], 'error': error, **({k: v for k, v in found.items() if k != 'texts'}
                                                                            if found else {'pages': []})}
        log(f"onpage: competitor research for {sum(1 for _, f, _ in outcomes if f)} pages, "
            f"{len(self.research.fetched_pages())} competitor pages fetched")
        done('onpage: competitor content research', begun)
        return {'contexts': contexts, 'competitors': {'pages': by_page, 'fetched': self.research.fetched_pages()}}


class ArticleGenerationNode:
    """Node: new blog articles (content studio) written from user demand + competitor research."""

    name = 'articles'

    def __init__(self, studio, writer):
        self.studio, self.writer = studio, writer

    def __call__(self, state):
        begun = start('onpage: content studio (new articles)')
        meta = state.get('reports_meta') or {}
        insights = {pid: ctx.get('competitor_insights') for pid, ctx in state['contexts'].items()}
        try:
            articles = self.studio.run(self.writer, contexts=state['contexts'], results=state.get('results') or {},
                                       insights=insights, meta=meta, run_date=state.get('run_date'), origin=meta.get('origin'))
        except Exception as error:  # noqa: BLE001 - articles never stop the page proposals from being written
            articles = {'status': 'failed', 'errors': [describe_error(error, 300)], 'articles': []}
        log('onpage: content studio ' + str(articles.get('status')) + (': ' + articles['reason'] if articles.get('reason') else ''))
        done('onpage: content studio (new articles)', begun)
        return {'articles': articles}


class SiteWideChangesNode:
    """Node: site-wide changes across all pages (e.g. robots.txt, sitemap, shared layout head tags), and the QA results
    of the pages whose planned title / description / H1 duplicates another page's (those changes become needs_input)."""

    name = 'site'

    def __init__(self, site_change_builder=None):
        self.site_change_builder = site_change_builder or SiteWideChangeBuilder()

    def __call__(self, state):
        meta = state.get('reports_meta') or {}
        results = state.get('results') or {}
        pages = {pid: PageContext(ctx, results.get(pid) or {}) for pid, ctx in state['contexts'].items()}
        site = self.site_change_builder.build(pages, origin=meta.get('origin'), run_date=state.get('run_date'))
        return {'site': site, 'results': mark_changes_duplicating_other_pages(pages, site['duplicates'])}


class WriteOnpageReportsNode:
    """Node: write seo_reports/onpage/."""

    name = 'write'

    def __init__(self, report_writer=None):
        self.report_writer = report_writer or OnpageReportWriter()

    def __call__(self, state):
        written = self.report_writer.write(state['out_dir'], state)
        log('onpage: wrote ' + str(len(written.get('files') or [])) + ' files to ' + state['out_dir'])
        return {'written': written}


# ---------------------------------------------------------------- node factory
ONE_NODE_PER_CHECK = 'check'


class SeoOptimizationNodeFactory:
    """Creates the graph nodes of SeoOptimizationWorkflow, in graph order, each with its injected collaborators.

    NODES_IN_GRAPH_ORDER is the one place to add, remove or reorder a node (Open/Closed). Each row is
    (node class, the names of the collaborators its constructor receives, in order). The row whose names start with
    ONE_NODE_PER_CHECK ('check') becomes one SeoCheckNode per check, in check run order. Collaborators:
        'checks'               the SEO checks in run order (expanded by ONE_NODE_PER_CHECK)
        'writer'               ContentWriter of the model checks and the article generation pipeline
        'research'             CompetitorResearch
        'studio'               ArticleGenerationPipeline
        'reports_loader', 'page_context_builder', 'site_change_builder', 'report_writer'
                               the deterministic collaborators of the load / site / write nodes
    Nodes are created when the graph is built (create_all_in_graph_order), so env settings they read
    (SEO_ONPAGE_MAX_PAGES, SEO_ONPAGE_CONCURRENCY) are read at that moment.
    """

    NODES_IN_GRAPH_ORDER = (
        (LoadReportsNode, ('reports_loader', 'page_context_builder')),   # 'load'
        (CompetitorResearchNode, ('research',)),                         # 'competitors'
        (SeoCheckNode, (ONE_NODE_PER_CHECK, 'writer')),                  # one node per check, named after the check
        (SiteWideChangesNode, ('site_change_builder',)),                 # 'site'
        (ArticleGenerationNode, ('studio', 'writer')),                   # 'articles'
        (WriteOnpageReportsNode, ('report_writer',)),                    # 'write'
    )

    def __init__(self, *, writer, checks, research, studio, reports_loader, page_context_builder, site_change_builder,
                 report_writer):
        self.collaborators = {'writer': writer, 'checks': tuple(checks), 'research': research, 'studio': studio,
                              'reports_loader': reports_loader, 'page_context_builder': page_context_builder,
                              'site_change_builder': site_change_builder, 'report_writer': report_writer}

    def create_all_in_graph_order(self):
        """Every node, load ... write, as a list (one SeoCheckNode per check)."""
        nodes = []
        for node_class, collaborator_names in self.NODES_IN_GRAPH_ORDER:
            if collaborator_names[:1] == (ONE_NODE_PER_CHECK,):
                others = [self.collaborators[name] for name in collaborator_names[1:]]
                nodes += [node_class(check, *others) for check in self.collaborators['checks']]
            else:
                nodes.append(node_class(*(self.collaborators[name] for name in collaborator_names)))
        return nodes


# ---------------------------------------------------------------- workflow
class SeoOptimizationWorkflow:
    """load -> competitors -> every check in run order -> site -> articles -> write.

    Collaborators are injected through the constructor (defaults built here, replaceable in tests):
    writer    ContentWriter used by model checks and the article generation pipeline
    checks    the SEO checks in run order (default: SeoCheckFactory().create_all_in_run_order())
    research  CompetitorResearch (fetcher + SERP source)
    studio    ArticleGenerationPipeline (SEO_ONPAGE_ARTICLES articles, 0 = off)
    reports_loader, page_context_builder, site_change_builder, report_writer
              the deterministic collaborators of the load / site / write nodes
    node_factory_class
              builds the graph nodes from those collaborators (default SeoOptimizationNodeFactory, called with them
              as keyword arguments)
    """

    def __init__(self, writer=None, checks=None, research=None, studio=None, *, reports_loader=None,
                 page_context_builder=None, site_change_builder=None, report_writer=None, node_factory_class=None):
        self.writer = writer or ContentWriter()
        self.checks = tuple(checks) if checks is not None else SeoCheckFactory().create_all_in_run_order()
        self.research = research or CompetitorResearch()
        self.studio = studio or ArticleGenerationPipeline(self.research)
        self.reports_loader = reports_loader or ExplorationReportsLoader()
        self.page_context_builder = page_context_builder or PageContextBuilder()
        self.site_change_builder = site_change_builder or SiteWideChangeBuilder()
        self.report_writer = report_writer or OnpageReportWriter()
        self.node_factory = (node_factory_class or SeoOptimizationNodeFactory)(
            writer=self.writer, checks=self.checks, research=self.research, studio=self.studio,
            reports_loader=self.reports_loader, page_context_builder=self.page_context_builder,
            site_change_builder=self.site_change_builder, report_writer=self.report_writer)

    def build_graph(self):
        graph = StateGraph(SeoOptimizationState)
        previous = START
        for node in self.node_factory.create_all_in_graph_order():
            # Every node runs inside a 'workflow_node' span of the agent run log ('onpage.load', 'onpage.page_plan').
            graph.add_node(node.name, logged_workflow_node('onpage', node.name, node))
            graph.add_edge(previous, node.name)
            previous = node.name
        graph.add_edge(previous, END)
        return graph.compile()

    def run(self, reports_dir, *, out_dir=None, site_url=None, run_date=None, only_pages=None):
        begun = start('onpage SEO workflow')
        state = self.build_graph().invoke({'reports_dir': str(reports_dir), 'out_dir': out_dir, 'site_url': site_url,
                                           'run_date': run_date, 'only_pages': only_pages or []})
        done('onpage SEO workflow', begun)
        return state


def build_seo_optimization_graph(writer=None):
    """The compiled LangGraph of a default SeoOptimizationWorkflow."""
    return SeoOptimizationWorkflow(writer).build_graph()


def run_seo_optimization(reports_dir, *, out_dir=None, site_url=None, run_date=None, only_pages=None, writer=None,
                         research=None, studio=None):
    """Function form of `SeoOptimizationWorkflow(writer, research=..., studio=...).run(reports_dir, ...)`."""
    return SeoOptimizationWorkflow(writer, research=research, studio=studio).run(
        reports_dir, out_dir=out_dir, site_url=site_url, run_date=run_date, only_pages=only_pages)
