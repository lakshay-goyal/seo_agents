"""Keyword research settings: market, research targets and numeric limits read from CLI values or SEO_KEYWORD_* env.

    market_from(...)    Market (country, location code, language) - CLI value > SEO_KEYWORD_* env > US / 2840 / en
    targets_from(...)   ResearchTargets with max_iterations from the CLI or SEO_KEYWORD_MAX_ITERATIONS
    env_int(name, d)    integer env var with a default (used for every SEO_KEYWORD_* limit)
"""

from __future__ import annotations

from dataclasses import replace
import os

from seo_agents.shared.errors.exceptions import ConfigurationError
from seo_agents.keyword_research.keyword_domain_models import Market, ResearchTargets

LANGUAGE_NAMES = {'en': 'English', 'es': 'Spanish', 'fr': 'French', 'de': 'German', 'it': 'Italian', 'pt': 'Portuguese',
                  'nl': 'Dutch', 'hi': 'Hindi', 'ja': 'Japanese', 'ko': 'Korean', 'zh': 'Chinese', 'ar': 'Arabic',
                  'ru': 'Russian', 'pl': 'Polish', 'sv': 'Swedish', 'tr': 'Turkish'}
MISSING_MODEL_KEY_FOR_KEYWORDS_MESSAGE = ('OPENROUTER_API_KEY is not set: the keyword stage needs a model to profile the business and propose '
                                          'keywords. Set it in .env (no keywords are invented without one).')


class KeywordResearchConfigError(ConfigurationError):
    """The stage cannot run (e.g. no OPENROUTER_API_KEY for the generator)."""


def env_int(name, default):
    value = os.getenv(name)
    return int(value) if value not in (None, '') else default


def market_from(country=None, location_code=None, language=None):
    language = (language or os.getenv('SEO_KEYWORD_LANGUAGE') or 'en').lower()
    return Market(country=(country or os.getenv('SEO_KEYWORD_COUNTRY') or 'US').upper(),
                  location_code=int(location_code or env_int('SEO_KEYWORD_LOCATION_CODE', 2840)),
                  language_code=language, language_name=LANGUAGE_NAMES.get(language, language))


def targets_from(targets=None, max_iterations=None):
    """Explicit max_iterations > explicit targets > SEO_KEYWORD_MAX_ITERATIONS > ResearchTargets default."""
    explicit = targets is not None
    targets = targets or ResearchTargets()
    iterations = max_iterations or (0 if explicit else env_int('SEO_KEYWORD_MAX_ITERATIONS', 0))
    return replace(targets, max_iterations=iterations) if iterations else targets
