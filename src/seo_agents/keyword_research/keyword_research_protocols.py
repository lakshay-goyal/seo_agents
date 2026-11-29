"""The three component interfaces of the keyword research stage (Protocols every implementation matches).

    keyword_data_collection/       ResearchToolkit         third-party data (DataForSEO, Google Ads, Search Console,
                                                           Trends, questions)
    keyword_candidate_generation/  KeywordGenerator        LLM: business profile + candidate keywords per page
                                                           (never invents metrics)
    keyword_evaluation/            KeywordJudge            deterministic gates + Jev (TypeSafe) judgments + decision table

Then one optional generator feature, KeywordGeneratorWithResearchContext (@runtime_checkable): the workflow checks it
with isinstance() instead of guessing with getattr(). The optional reporting features (metadata, Jev mode, filters,
costs) are in keyword_report_metadata_types.py.
"""

from __future__ import annotations

from typing import Protocol, runtime_checkable

from seo_agents.keyword_research.keyword_domain_models import (BusinessProfile, JudgeVerdict, KeywordCandidate, KeywordEvidence,
                                                               KeywordRecord, Market, PageBrief, ResearchTargets, SerpSnapshot)

# ---------------------------------------------------------------- component interfaces
class ResearchToolkit(Protocol):
    """keyword_data_collection/keyword_data_aggregator.py (clients in external_service_clients/keyword_data_apis/). Aggregates every configured provider; missing credentials -> provider skipped."""

    def available_providers(self) -> list[str]: ...
    def enrich(self, keywords: list[str], market: Market, *, page: PageBrief | None = None) -> dict[str, KeywordEvidence]: ...
    def expand(self, seeds: list[str], market: Market, *, limit: int = 50) -> list[KeywordCandidate]: ...
    def questions(self, seeds: list[str], market: Market, *, limit: int = 30) -> list[KeywordCandidate]: ...
    def serp(self, keyword: str, market: Market, *, raise_errors: bool = False) -> SerpSnapshot | None: ...
    def competitor_urls(self, keywords: list[str], market: Market, *, own_domain: str | None, limit: int = 5) -> list[str]: ...
    def competitor_keywords(self, url: str, market: Market, *, limit: int = 100) -> list[KeywordCandidate]: ...
    def page_queries(self, page_url: str, market: Market) -> list[KeywordCandidate]: ...   # GSC
    def compare_trends(self, keywords: list[str], market: Market) -> dict[str, dict]: ...   # interest over time + regions


class KeywordGenerator(Protocol):
    """keyword_candidate_generation/llm_keyword_generator.py (LLM). The minimum a generator must offer; a generator
    that also takes the optional research context implements KeywordGeneratorWithResearchContext below."""

    def profile_business(self, site_packet: dict, market: Market) -> BusinessProfile: ...
    def generate(self, page: PageBrief, business: BusinessProfile, *, needs: dict[str, int],
                 competitor_keywords: list[KeywordCandidate], accepted: list[KeywordRecord],
                 rejected: list[KeywordRecord], iteration: int, limit: int) -> list[KeywordCandidate]: ...


class KeywordJudge(Protocol):
    """keyword_evaluation/jev_keyword_judge.py (gates + Jev + decision table)."""

    def judge(self, page: PageBrief, business: BusinessProfile, candidates: list[KeywordCandidate],
              evidence: dict[str, KeywordEvidence], *, accepted: list[KeywordRecord],
              targets: ResearchTargets) -> list[JudgeVerdict]: ...
    def same_intent(self, pairs: list[tuple[str, str]], evidence: dict[str, KeywordEvidence]) -> dict[tuple[str, str], float]: ...


# ---------------------------------------------------------------- optional generator feature
# Interface Segregation: the three contracts above are all the workflow needs. A generator MAY also accept research
# context; the workflow asks `isinstance(generator, KeywordGeneratorWithResearchContext)` before passing it.
# @runtime_checkable: isinstance() only checks that the attributes exist (inspect.getattr_static), not their types.
@runtime_checkable
class KeywordGeneratorWithResearchContext(KeywordGenerator, Protocol):
    """A KeywordGenerator whose generate() also takes optional research context (LlmKeywordGenerator).

    `optional_generate_arguments` names the optional generate() keyword arguments it accepts, out of
    'competitor_evidence' ({keyword: KeywordEvidence} of the competitor keywords) and 'site_pages'
    ([{'page_id', 'url', 'title'}] of the whole site). The workflow passes exactly those; a plain KeywordGenerator
    gets neither (KeywordResearchWorkflow.generator_extras).
    """

    optional_generate_arguments: frozenset[str]

    def generate(self, page: PageBrief, business: BusinessProfile, *, needs: dict[str, int],
                 competitor_keywords: list[KeywordCandidate], accepted: list[KeywordRecord],
                 rejected: list[KeywordRecord], iteration: int, limit: int,
                 competitor_evidence: dict[str, KeywordEvidence] | None = None,
                 site_pages: list[dict] | None = None) -> list[KeywordCandidate]: ...
