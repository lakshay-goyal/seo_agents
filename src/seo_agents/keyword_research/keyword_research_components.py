"""KeywordResearchComponents: the toolkit, generator and judge of one KeywordResearchWorkflow, and their optional features.

Each component is injected or built on first use by KeywordResearchComponentFactory, so importing or wiring the
workflow does not load providers, models or Jev. The graph nodes receive this object (not the workflow) and ask it
for the one component they use.

    toolkit / generator / judge   keyword_research_protocols.ResearchToolkit / KeywordGenerator / KeywordJudge
    set_judge_evidence_dir(dir)   where the default Jev judge logs its payloads; set by the 'load' node before the
                                  first use of `judge`
    create_keyword_to_page_assigner()   the site-wide KeywordToPageAssigner over the judge (the 'map' node)

Optional component features (Interface Segregation): every extra feature is its own small Protocol
(KeywordGeneratorWithResearchContext in keyword_research_protocols.py, the Reports* ones in
keyword_report_metadata_types.py), checked by name before use:
    generator_extras()  KeywordGeneratorWithResearchContext  pass competitor_evidence / site_pages to generate() only
                                                             when the generator lists them in optional_generate_arguments
    jev_mode()          ReportsJevMode                       the judge's `mode`        (else None)
    judge_filters()     ReportsJudgeFilters                  the judge's `filters`     (else {}; only a dict is kept)
    costs()             ReportsCosts                         each component's `usage`  (else left out)
The test fakes implement only the three base contracts, which is exactly why these features are optional.
"""

from __future__ import annotations

from seo_agents.keyword_research.keyword_report_metadata_types import ReportsCosts, ReportsJevMode, ReportsJudgeFilters
from seo_agents.keyword_research.keyword_research_component_factory import KeywordResearchComponentFactory
from seo_agents.keyword_research.keyword_research_protocols import KeywordGeneratorWithResearchContext


class KeywordResearchComponents:
    """toolkit / generator / judge, each injected or built lazily by `component_factory`."""

    def __init__(self, toolkit=None, generator=None, judge=None, *, component_factory=None):
        self._toolkit, self._generator, self._judge = toolkit, generator, judge
        self.component_factory = component_factory or KeywordResearchComponentFactory()
        self.judge_evidence_dir = None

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

    @property
    def generator_is_available(self):
        """True when a generator was injected or already built (then no OpenRouter key is needed to build one)."""
        return self._generator is not None

    def set_judge_evidence_dir(self, evidence_dir):
        """Where the default Jev judge logs its payloads (<out_dir>/jev/). It only matters while the judge is not
        injected and not built yet."""
        self.judge_evidence_dir = evidence_dir

    def create_keyword_to_page_assigner(self):
        """A KeywordToPageAssigner over the judge, built when the map step runs (its SEO_KEYWORD_* thresholds are read
        at that moment)."""
        return self.component_factory.create_keyword_to_page_assigner(self.judge)

    # ------------------------------------------------------------ optional features (keyword_report_metadata_types.Reports*)
    def generator_extras(self, **extras):
        """The optional generate() kwargs (competitor_evidence, site_pages) that the generator in use declares in
        `optional_generate_arguments` (KeywordGeneratorWithResearchContext); none for a plain generator."""
        generator = self.generator
        accepted = (generator.optional_generate_arguments if isinstance(generator, KeywordGeneratorWithResearchContext)
                    else frozenset())
        return {name: value for name, value in extras.items() if name in accepted}

    @staticmethod
    def read_capability_value(member):
        """A capability member may be a plain value or a zero-argument method: return the value either way."""
        return member() if callable(member) else member

    def jev_mode(self):
        """The judge's mode (ReportsJevMode), or None when the judge does not report one."""
        judge = self.judge
        return self.read_capability_value(judge.mode) if isinstance(judge, ReportsJevMode) else None

    def judge_filters(self):
        """The judge's filters (ReportsJudgeFilters) when they are a dict, else {}."""
        judge = self.judge
        filters = self.read_capability_value(judge.filters) if isinstance(judge, ReportsJudgeFilters) else None
        return filters if isinstance(filters, dict) else {}

    def costs(self):
        """{'toolkit'|'generator'|'judge': usage} from the already built components that report costs (ReportsCosts).
        Components that were never built are not built here."""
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
