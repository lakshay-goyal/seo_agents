"""Step 4 of the pipeline: the LangGraph workflow that finds, measures, judges and maps keywords for every page.

Outer graph (site level, one pass):

    START
      -> load                  PageBriefSelector (ExplorationReportsLoader + PageContextBuilder) -> PageBrief per page,
                               own domain, Market + ResearchTargets (CLI / SEO_KEYWORD_*), available providers
      -> business_profile      generator.profile_business(site packet) once; CLI competitors merged in
      -> competitor_discovery  per page: seed queries -> toolkit.competitor_urls -> toolkit.competitor_keywords(url)
                               (REVERSE research on the top competitor URLs) + toolkit.page_queries (GSC demand);
                               the most relevant SEO_KEYWORD_COMPETITOR_ENRICH of them are enriched up front so the
                               generator sees their volume / difficulty / position
      -> research_loop         pages in parallel (SEO_KEYWORD_CONCURRENCY), each runs the compiled page loop below
      -> map                   KeywordToPageAssigner: cannibalization guard (judge.same_intent), one primary per page,
                               PageKeywordPlan per page (slots, intent, journey, cluster, competitor URLs, gaps)
      -> write                 KeywordReportWriter -> seo_reports/keywords/
    END

Page loop (a compiled per-page subgraph with a real conditional edge, invoked once per page):

    START -> generate -> expand -> enrich -> judge --should_continue--> generate   (needs left, budget left, new input)
                ^                                         |
                +-----------------------------------------+-------------> finish -> END
                                                            quota met | iteration >= max_iterations | no new candidates

    generate  needs = targets - accepted per slot; generator.generate(... accepted = this page's accepts + every other
              page's accepts so far (anti-cannibalization), rejected (with codes and reasons), competitor_evidence ...)
    expand    provider expansions: toolkit.expand on last iteration's accepts (or the page seeds), toolkit.questions
              when questions are still needed; they join a per-page pool together with the competitor/GSC keywords,
              and the most relevant pool items (needed kinds first) fill the batch up to candidates_per_iteration
    enrich    toolkit.enrich(batch, page=...) + toolkit.compare_trends in groups of 5 (seasonality, regions)
    judge     judge.judge(...) -> one KeywordRecord per candidate (a missing verdict is REVIEW + judge_error)
    finish    pool items never judged are recorded as `unevaluated` so the CSV holds every candidate

Why a per-page subgraph rather than one big batch state: pages are independent until mapping, each page stops at a
different iteration, and a subgraph keeps the loop a plain LangGraph conditional edge over one page's state while
the outer graph stays linear. The research_loop node fans the pages out over a ThreadPoolExecutor exactly like the
SEO optimization SeoCheckNode does. Tools: shared/config/agent_tool_registry.py.

Where things are: build_graph() and build_page_loop() below wire both graphs (node names, the collaborators each
node receives, edges). The nodes with their own logic are classes in keyword_research_nodes/ (one module each);
'map' and 'write' are the two short methods map_keywords_to_pages() and write_keyword_reports() of this class.
Nodes receive KeywordResearchComponents (keyword_research_components.py: toolkit / generator / judge, injected or
built on first use, and the readers of their optional features), never this workflow. Other files:
keyword_research_settings.py (market, targets, env limits), keyword_research_state.py (state types, node names, stop
rule, should_continue).
"""

from __future__ import annotations

from langgraph.graph import END, START, StateGraph

from seo_agents.keyword_research.keyword_report_output.keyword_report_writer import KeywordReportWriter
from seo_agents.keyword_research.keyword_research_components import KeywordResearchComponents
from seo_agents.keyword_research.keyword_research_nodes.business_profile_node import BusinessProfileNode
from seo_agents.keyword_research.keyword_research_nodes.competitor_discovery_node import CompetitorDiscoveryNode
from seo_agents.keyword_research.keyword_research_nodes.enrich_keyword_metrics_node import EnrichKeywordMetricsNode
from seo_agents.keyword_research.keyword_research_nodes.expand_keyword_candidates_node import ExpandKeywordCandidatesNode
from seo_agents.keyword_research.keyword_research_nodes.finish_page_loop_node import FinishPageLoopNode
from seo_agents.keyword_research.keyword_research_nodes.generate_keyword_candidates_node import GenerateKeywordCandidatesNode
from seo_agents.keyword_research.keyword_research_nodes.judge_keyword_candidates_node import JudgeKeywordCandidatesNode
from seo_agents.keyword_research.keyword_research_nodes.load_page_briefs_node import LoadPageBriefsNode
from seo_agents.keyword_research.keyword_research_nodes.research_loop_node import ResearchLoopNode
from seo_agents.keyword_research.keyword_research_nodes.site_accepted_keywords import SiteAcceptedKeywords
from seo_agents.keyword_research.keyword_research_settings import (MISSING_MODEL_KEY_FOR_KEYWORDS_MESSAGE, KeywordResearchConfigError,
                                                                   market_from, targets_from)
from seo_agents.keyword_research.keyword_research_state import KeywordResearchState, PageLoopState, should_continue
from seo_agents.keyword_research.page_brief_selector import PageBriefSelector
from seo_agents.shared.observability.workflow_node_logging import logged_workflow_node
from seo_agents.shared.precondition_verifiers.environment_verifier import EnvironmentVerifier
from seo_agents.shared.workflow_support.step_logger import done, log, start
from seo_agents.shared.workflow_support.utc_timestamp import utc_now_iso_with_offset
from seo_agents.utils.config import setting_int


class KeywordResearchWorkflow:
    """load -> business_profile -> competitor_discovery -> research_loop (page subgraph) -> map -> write.

    toolkit / generator / judge implement keyword_research_protocols.ResearchToolkit / KeywordGenerator / KeywordJudge; when
    omitted the provider / LLM / Jev implementations are built on first use by `component_factory`
    (KeywordResearchComponentFactory by default). They are held by `self.components` (KeywordResearchComponents).
    page_brief_selector (reads the exploration JSON) and keyword_report_writer (writes seo_reports/keywords/) default
    to PageBriefSelector and KeywordReportWriter; site_accepted_keywords (shared by the parallel page loops) defaults
    to a new SiteAcceptedKeywords. verifier (default EnvironmentVerifier) checks OPENROUTER_API_KEY in run() when no
    generator was injected.
    """

    def __init__(self, toolkit=None, generator=None, judge=None, *, targets=None, concurrency=None,
                 component_factory=None, page_brief_selector=None, keyword_report_writer=None,
                 site_accepted_keywords=None, verifier=None):
        self.components = KeywordResearchComponents(toolkit, generator, judge, component_factory=component_factory)
        self.verifier = verifier or EnvironmentVerifier()
        self.page_brief_selector = page_brief_selector or PageBriefSelector()
        self.keyword_report_writer = keyword_report_writer or KeywordReportWriter()
        self.site_accepted_keywords = site_accepted_keywords or SiteAcceptedKeywords()
        self.targets = targets
        self.concurrency = max(1, concurrency or setting_int('SEO_KEYWORD_CONCURRENCY', empty_means_default=True))
        self.competitor_urls = setting_int('SEO_KEYWORD_COMPETITOR_URLS', empty_means_default=True)
        self.competitor_keyword_limit = setting_int('SEO_KEYWORD_COMPETITOR_KEYWORDS', empty_means_default=True)
        self.expand_limit = setting_int('SEO_KEYWORD_EXPAND_LIMIT', empty_means_default=True)
        self.question_limit = setting_int('SEO_KEYWORD_QUESTION_LIMIT', empty_means_default=True)
        self.competitor_enrich = setting_int('SEO_KEYWORD_COMPETITOR_ENRICH', empty_means_default=True)

    # ------------------------------------------------------------ the two short outer-graph steps
    def map_keywords_to_pages(self, state):
        """'map': the site-wide keyword-to-page map. The KeywordToPageAssigner uses the judge's same_intent() to guard
        against cannibalization, keeps one primary per page and builds one PageKeywordPlan per page."""
        begun = start('keyword research: map keywords to pages')
        assigner = self.components.create_keyword_to_page_assigner()
        mapping = assigner.map(state['pages'], state.get('page_results') or {}, business=state.get('business'),
                               targets=state['targets'])
        done('keyword research: map keywords to pages', begun)
        return {'mapping': mapping}

    def write_keyword_reports(self, state):
        """'write': seo_reports/keywords/ with the run's costs and the judge's filters (optional component features
        that contribute nothing when a component lacks them) and the generation timestamp."""
        state = {**state, 'costs': self.components.costs(), 'judge_filters': self.components.judge_filters(),
                 'generated_at': utc_now_iso_with_offset()}
        written = self.keyword_report_writer.write(state['out_dir'], state)
        log('keyword research: wrote ' + str(len(written['files'])) + ' files to ' + written['out_dir'])
        return {'written': written, 'costs': state['costs'], 'judge_filters': state['judge_filters'],
                'generated_at': state['generated_at']}

    # ------------------------------------------------------------ graphs
    def build_page_loop(self):
        """The compiled per-page subgraph: generate -> expand -> enrich -> judge -> (generate | finish)."""
        components = self.components
        nodes = (('generate', GenerateKeywordCandidatesNode(components, self.site_accepted_keywords)),
                 ('expand', ExpandKeywordCandidatesNode(components, expand_limit=self.expand_limit,
                                                        question_limit=self.question_limit)),
                 ('enrich', EnrichKeywordMetricsNode(components)),
                 ('judge', JudgeKeywordCandidatesNode(components, self.site_accepted_keywords)),
                 ('finish', FinishPageLoopNode()))
        graph = StateGraph(PageLoopState)
        for node_name, node in nodes:
            # Every node runs inside a 'workflow_node' span of the agent run log ('keyword_research.page_loop.generate').
            graph.add_node(node_name, logged_workflow_node('keyword_research.page_loop', node_name, node))
        graph.add_edge(START, 'generate')
        graph.add_edge('generate', 'expand')
        graph.add_edge('expand', 'enrich')
        graph.add_edge('enrich', 'judge')
        graph.add_conditional_edges('judge', should_continue, {'generate': 'generate', 'finish': 'finish'})
        graph.add_edge('finish', END)
        return graph.compile()

    def build_graph(self):
        """The compiled outer graph, one straight line: load -> business_profile -> competitor_discovery ->
        research_loop -> map -> write."""
        components = self.components
        nodes = (('load', LoadPageBriefsNode(self.page_brief_selector, components)),
                 ('business_profile', BusinessProfileNode(components)),
                 ('competitor_discovery', CompetitorDiscoveryNode(components, concurrency=self.concurrency,
                                                                  competitor_url_limit=self.competitor_urls,
                                                                  competitor_keyword_limit=self.competitor_keyword_limit,
                                                                  competitor_enrich_limit=self.competitor_enrich)),
                 ('research_loop', ResearchLoopNode(self.build_page_loop(), concurrency=self.concurrency)),
                 ('map', self.map_keywords_to_pages),
                 ('write', self.write_keyword_reports))
        graph = StateGraph(KeywordResearchState)
        previous = START
        for node_name, node in nodes:
            # Every node runs inside a 'workflow_node' span of the agent run log ('keyword_research.load').
            graph.add_node(node_name, logged_workflow_node('keyword_research', node_name, node))
            graph.add_edge(previous, node_name)
            previous = node_name
        graph.add_edge(previous, END)
        return graph.compile()

    def run(self, reports_dir, *, out_dir=None, site_url=None, only_pages=None, competitors=None, market=None,
            max_iterations=None):
        self.site_accepted_keywords.clear()
        if not self.components.generator_is_available:  # an injected generator needs no OpenRouter key
            self.verifier.require('OPENROUTER_API_KEY', MISSING_MODEL_KEY_FOR_KEYWORDS_MESSAGE, error=KeywordResearchConfigError)
        begun = start('keyword research workflow')
        state = self.build_graph().invoke({
            'reports_dir': str(reports_dir), 'out_dir': out_dir, 'site_url': site_url, 'only_pages': only_pages or [],
            'cli_competitors': competitors or [], 'market': market or market_from(),
            'targets': targets_from(self.targets, max_iterations)})
        done('keyword research workflow', begun)
        return state


def build_keyword_research_graph(toolkit=None, generator=None, judge=None):
    """The compiled outer LangGraph of a KeywordResearchWorkflow."""
    return KeywordResearchWorkflow(toolkit, generator, judge).build_graph()


def run_keyword_research(reports_dir, **kwargs):
    """Function form of `KeywordResearchWorkflow().run(reports_dir, ...)` with the default components."""
    components = {k: kwargs.pop(k) for k in ('toolkit', 'generator', 'judge') if k in kwargs}
    return KeywordResearchWorkflow(**components).run(reports_dir, **kwargs)
