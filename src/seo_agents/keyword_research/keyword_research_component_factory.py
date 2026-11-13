"""Builds the default components of keyword research: data toolkit, keyword generator, keyword judge and page assigner.

    create_toolkit()             KeywordDataAggregator over every provider configured in env (keyword_research_protocols.ResearchToolkit)
    create_generator()           LlmKeywordGenerator: model-backed business profile + candidates (keyword_research_protocols.KeywordGenerator)
    create_judge(evidence_dir)   JevKeywordJudge from env, logging Jev payloads under evidence_dir (keyword_research_protocols.KeywordJudge)
    create_keyword_to_page_assigner(judge)
                                 KeywordToPageAssigner (site-wide map; reads SEO_KEYWORD_* thresholds when created)

KeywordResearchComponents asks this factory only for components that were not injected, and only on first use, so
importing the workflow does not import providers, models or Jev.
"""

from __future__ import annotations


class KeywordResearchComponentFactory:
    """Factory: the default toolkit / generator / judge / page assigner of KeywordResearchWorkflow (imported lazily)."""

    def create_toolkit(self):
        from seo_agents.keyword_research.keyword_data_collection.keyword_data_aggregator import KeywordDataAggregator
        return KeywordDataAggregator.from_env()

    def create_generator(self):
        from seo_agents.keyword_research.keyword_candidate_generation.llm_keyword_generator import LlmKeywordGenerator
        return LlmKeywordGenerator()

    def create_judge(self, evidence_dir=None):
        from seo_agents.keyword_research.keyword_evaluation.jev_keyword_judge import JevKeywordJudge
        return JevKeywordJudge.from_env(evidence_dir=evidence_dir)

    def create_keyword_to_page_assigner(self, judge):
        """Built when the map step runs (KeywordResearchComponents.create_keyword_to_page_assigner()), not earlier: its
        env thresholds and the lazily built judge are read at that moment."""
        from seo_agents.keyword_research.keyword_page_assignment.keyword_to_page_assigner import KeywordToPageAssigner
        return KeywordToPageAssigner(judge)
