"""Keyword evidence from deterministic third-party data (clients in seo_agents.infrastructure.seo_providers).

The LLM never invents metrics: every number in KeywordEvidence comes from here, with provenance.
"""

from seo_agents.keyword_research.evidence.research_toolkit import ProviderResearchToolkit

__all__ = ['ProviderResearchToolkit']
