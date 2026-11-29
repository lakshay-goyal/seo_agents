"""Keyword candidate generation (LLM): one business profile per site + candidate keywords per page. Never invents metrics.

Files, in reading order:
    llm_keyword_generator.py         LlmKeywordGenerator: the keyword_research_protocols.KeywordGenerator used by the workflow
    business_profiler.py             BusinessProfiler: the business profile (brand, offering, competitors) from the packet
    keyword_skill_writer.py          KeywordSkillWriter: skill prompt -> model JSON -> validator -> repair loop
    business_profile_validation.py   validate_business_profile(): brand / competitors grounded in the site packet
    candidate_validation.py          validate_candidates(): one page's candidates (kind, tail, intent, needs, duplicates)
    keyword_text_checks.py           normalize_keyword(), language script, question form, competitor brand terms
    metric_field_guard.py            metric_errors(): the model never outputs metrics (volume, difficulty, ...)
    keyword_generation_limits.py     KEYWORD_GENERATION_LIMITS: numeric limits rendered into the prompts and enforced by the validators
"""

from seo_agents.keyword_research.keyword_candidate_generation.business_profile_validation import validate_business_profile
from seo_agents.keyword_research.keyword_candidate_generation.business_profiler import BusinessProfiler
from seo_agents.keyword_research.keyword_candidate_generation.candidate_validation import CandidateBatch, validate_candidates
from seo_agents.keyword_research.keyword_candidate_generation.keyword_generation_limits import KEYWORD_GENERATION_LIMITS
from seo_agents.keyword_research.keyword_candidate_generation.keyword_text_checks import normalize_keyword
from seo_agents.keyword_research.keyword_candidate_generation.llm_keyword_generator import LlmKeywordGenerator
from seo_agents.keyword_research.keyword_candidate_generation.keyword_skill_writer import KeywordSkillWriter, KeywordSkillWriterFailed

__all__ = ['KEYWORD_GENERATION_LIMITS', 'BusinessProfiler', 'CandidateBatch', 'KeywordSkillWriter', 'KeywordSkillWriterFailed', 'LlmKeywordGenerator',
           'normalize_keyword', 'validate_business_profile', 'validate_candidates']
