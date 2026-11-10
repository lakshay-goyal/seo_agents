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
SEO optimization SeoCheckNode does. Components (toolkit, generator, judge) are injected or built lazily by
KeywordResearchComponentFactory, so importing this module does not load them. Tools: shared/config/agent_tool_registry.py.

Files of this workflow: keyword_research_settings.py (market, targets, env limits), keyword_research_state.py (state
types, node names, stop rule, should_continue), keyword_research_nodes/ (one module per node, built by
KeywordResearchNodeFactory in graph order), keyword_research_component_factory.py.

Optional component features (Interface Segregation): the keyword_research_protocols.py Protocols ResearchToolkit /
KeywordGenerator / KeywordJudge are all a component must implement. Every extra feature is its own small Protocol
(KeywordGeneratorWithResearchContext in keyword_research_protocols.py, the Reports* ones in
keyword_report_metadata_types.py), and the workflow checks for it by name before using it:
    generator_extras()  KeywordGeneratorWithResearchContext  pass competitor_evidence / site_pages to generate() only
                                                             when the generator lists them in optional_generate_arguments
    jev_mode()          ReportsJevMode                       the judge's `mode`        (else None)
    judge_filters()     ReportsJudgeFilters                  the judge's `filters`     (else {}; only a dict is kept)
    costs()             ReportsCosts                         each component's `usage`  (else left out)
GenerateKeywordCandidatesNode does the same for ReportsGenerationMetadata (the generator's `last_meta`). The test fakes implement
only the three base contracts, which is exactly why these features are optional.
"""

from __future__ import annotations

from langgraph.graph import END, START, StateGraph

from seo_agents.keyword_research.keyword_research_protocols import KeywordGeneratorWithResearchContext
from seo_agents.keyword_research.keyword_report_metadata_types import ReportsCosts, ReportsJevMode, ReportsJudgeFilters
from seo_agents.keyword_research.keyword_report_output.keyword_report_writer import KeywordReportWriter
from seo_agents.keyword_research.keyword_research_component_factory import KeywordResearchComponentFactory
from seo_agents.keyword_research.keyword_research_nodes.keyword_research_node_factory import KeywordResearchNodeFactory
from seo_agents.keyword_research.keyword_research_nodes.site_accepted_keywords import SiteAcceptedKeywords
from seo_agents.keyword_research.keyword_research_settings import (MISSING_MODEL_KEY_FOR_KEYWORDS_MESSAGE, KeywordResearchConfigError, env_int,
                                                                   market_from, targets_from)
from seo_agents.keyword_research.keyword_research_state import KeywordResearchState, PageLoopState, should_continue
from seo_agents.keyword_research.page_brief_selector import PageBriefSelector
from seo_agents.shared.observability.workflow_node_logging import logged_workflow_node
from seo_agents.shared.workflow_support.step_logger import done, start
from seo_agents.shared.precondition_verifiers.environment_verifier import EnvironmentVerifier


class KeywordResearchWorkflow:
    """load -> business_profile -> competitor_discovery -> research_loop (page subgraph) -> map -> write.

    toolkit / generator / judge implement keyword_research_protocols.ResearchToolkit / KeywordGenerator / KeywordJudge; when omitted
    the provider / LLM / Jev implementations are built on first use by `component_factory`
    (KeywordResearchComponentFactory by default). page_brief_selector (reads the exploration JSON) and
    keyword_report_writer (writes seo_reports/keywords/) default to PageBriefSelector and KeywordReportWriter.
    The graph nodes are built by KeywordResearchNodeFactory, which hands every node this workflow,
    GenerateKeywordCandidatesNode and JudgeKeywordCandidatesNode the run's SiteAcceptedKeywords, LoadPageBriefsNode the
    page_brief_selector and WriteKeywordReportsNode the keyword_report_writer.
    Both are injectable: site_accepted_keywords (default: a new SiteAcceptedKeywords) and node_factory_class (default:
    KeywordResearchNodeFactory, called as node_factory_class(workflow, site_accepted_keywords, page_brief_selector,
    keyword_report_writer)). verifier (default EnvironmentVerifier) checks OPENROUTER_API_KEY in run() when no generator
    was injected.
    """

    def __init__(self, toolkit=None, generator=None, judge=None, *, targets=None, concurrency=None,
                 component_factory=None, page_brief_selector=None, keyword_report_writer=None,
                 site_accepted_keywords=None, node_factory_class=None, verifier=None):
        self._toolkit, self._generator, self._judge = toolkit, generator, judge
        self.verifier = verifier or EnvironmentVerifier()
        self.component_factory = component_factory or KeywordResearchComponentFactory()
        self.page_brief_selector = page_brief_selector or PageBriefSelector()
        self.keyword_report_writer = keyword_report_writer or KeywordReportWriter()
        self.targets = targets
        self.concurrency = max(1, concurrency or env_int('SEO_KEYWORD_CONCURRENCY', 3))
        self.competitor_urls = env_int('SEO_KEYWORD_COMPETITOR_URLS', 3)
        self.competitor_keyword_limit = env_int('SEO_KEYWORD_COMPETITOR_KEYWORDS', 100)
        self.expand_limit = env_int('SEO_KEYWORD_EXPAND_LIMIT', 50)
        self.question_limit = env_int('SEO_KEYWORD_QUESTION_LIMIT', 30)
        self.competitor_enrich = env_int('SEO_KEYWORD_COMPETITOR_ENRICH', 30)
        self.judge_evidence_dir = None
        self.site_accepted_keywords = site_accepted_keywords or SiteAcceptedKeywords()
        self.node_factory = (node_factory_class or KeywordResearchNodeFactory)(self, self.site_accepted_keywords,
                                                                               self.page_brief_selector,
                                                                               self.keyword_report_writer)

    def set_judge_evidence_dir(self, evidence_dir):
        """Where the default Jev judge logs its payloads (<out_dir>/jev/). LoadPageBriefsNode sets it before the first use of
        `judge`; it only matters when the judge is not injected and not built yet."""
        self.judge_evidence_dir = evidence_dir

    def generator_extras(self, **extras):
        """The optional generate() kwargs (competitor_evidence, site_pages) that the generator in use declares in
        `optional_generate_arguments` (keyword_research_protocols.KeywordGeneratorWithResearchContext); none for a plain generator."""
        generator = self.generator
        accepted = (generator.optional_generate_arguments if isinstance(generator, KeywordGeneratorWithResearchContext)
                    else frozenset())
        return {name: value for name, value in extras.items() if name in accepted}

    # ------------------------------------------------------------ components (lazy, built by the component factory)
    @property
    def toolkit(self):
        if self._toolkit is None:
            self._toolkit = self.component_factory.create_toolkit()
        return self._toolkit

    @property
    def generator(self):
        if self._generator is None:
            self._generator = self.component_factory.create_generator()
        return self._generator

    @property
    def judge(self):
        if self._judge is None:
            self._judge = self.component_factory.create_judge(self.judge_evidence_dir)
        return self._judge

    # ------------------------------------------------------------ optional capabilities (keyword_report_metadata_types.Reports*)
    @staticmethod
    def read_capability_value(member):
        """A capability member may be a plain value or a zero-argument method: return the value either way."""
        return member() if callable(member) else member

    def jev_mode(self):
        """The judge's mode (keyword_report_metadata_types.ReportsJevMode), or None when the judge does not report one."""
        judge = self.judge
        return self.read_capability_value(judge.mode) if isinstance(judge, ReportsJevMode) else None

    def judge_filters(self):
        """The judge's filters (keyword_report_metadata_types.ReportsJudgeFilters) when they are a dict, else {}."""
        judge = self.judge
        filters = self.read_capability_value(judge.filters) if isinstance(judge, ReportsJudgeFilters) else None
        return filters if isinstance(filters, dict) else {}

    def costs(self):
        """{'toolkit'|'generator'|'judge': usage} from the already built components that report costs
        (keyword_report_metadata_types.ReportsCosts). Components that were never built are not built here."""
        out = {}
        for name, component in (('toolkit', self._toolkit), ('generator', self._generator), ('judge', self._judge)):
            usage = component.usage if isinstance(component, ReportsCosts) else None
            try:
                usage = self.read_capability_value(usage)
            except Exception:  # noqa: BLE001 - cost reporting is best effort
                usage = None
            if usage:
                out[name] = usage
        return out

    # ------------------------------------------------------------ graphs
    def build_page_loop(self):
        graph = StateGraph(PageLoopState)
        for node in self.node_factory.create_page_loop_nodes_in_graph_order():
            # Every node runs inside a 'workflow_node' span of the agent run log ('keyword_research.page_loop.generate').
            graph.add_node(node.name, logged_workflow_node('keyword_research.page_loop', node.name, node))
        graph.add_edge(START, 'generate')
        graph.add_edge('generate', 'expand')
        graph.add_edge('expand', 'enrich')
        graph.add_edge('enrich', 'judge')
        graph.add_conditional_edges('judge', should_continue, {'generate': 'generate', 'finish': 'finish'})
        graph.add_edge('finish', END)
        return graph.compile()

    def build_graph(self):
        graph = StateGraph(KeywordResearchState)
        previous = START
        for node in self.node_factory.create_site_nodes_in_graph_order():
            # Every node runs inside a 'workflow_node' span of the agent run log ('keyword_research.load').
            graph.add_node(node.name, logged_workflow_node('keyword_research', node.name, node))
            graph.add_edge(previous, node.name)
            previous = node.name
        graph.add_edge(previous, END)
        return graph.compile()

    def run(self, reports_dir, *, out_dir=None, site_url=None, only_pages=None, competitors=None, market=None,
            max_iterations=None):
        self.site_accepted_keywords.clear()
        if self._generator is None:  # an injected generator needs no OpenRouter key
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
