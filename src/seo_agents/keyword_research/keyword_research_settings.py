"""Keyword research settings: market and research targets from CLI values or the SEO_KEYWORD_* settings.

    market_from(...)    Market (country, location code, language) - CLI value > SEO_KEYWORD_* setting (utils/config.py)
    targets_from(...)   ResearchTargets with max_iterations from the CLI or SEO_KEYWORD_MAX_ITERATIONS

The numeric SEO_KEYWORD_* limits are read with setting_int(name, empty_means_default=True) (utils/config.py).
"""

from __future__ import annotations

from dataclasses import replace

from seo_agents.shared.errors.exceptions import ConfigurationError
from seo_agents.keyword_research.keyword_domain_models import Market, ResearchTargets
from seo_agents.utils.config import setting_int, setting_text

LANGUAGE_NAMES = {'en': 'English', 'es': 'Spanish', 'fr': 'French', 'de': 'German', 'it': 'Italian', 'pt': 'Portuguese',
                  'nl': 'Dutch', 'hi': 'Hindi', 'ja': 'Japanese', 'ko': 'Korean', 'zh': 'Chinese', 'ar': 'Arabic',
                  'ru': 'Russian', 'pl': 'Polish', 'sv': 'Swedish', 'tr': 'Turkish'}
MISSING_MODEL_KEY_FOR_KEYWORDS_MESSAGE = ('OPENROUTER_API_KEY is not set: the keyword stage needs a model to profile the business and propose '
                                          'keywords. Set it in .env (no keywords are invented without one).')


class KeywordResearchConfigError(ConfigurationError):
    """The stage cannot run (e.g. no OPENROUTER_API_KEY for the generator)."""


def market_from(country=None, location_code=None, language=None):
    language = (language or setting_text('SEO_KEYWORD_LANGUAGE', empty_means_default=True)).lower()
    return Market(country=(country or setting_text('SEO_KEYWORD_COUNTRY', empty_means_default=True)).upper(),
                  location_code=int(location_code or setting_int('SEO_KEYWORD_LOCATION_CODE', empty_means_default=True)),
                  language_code=language, language_name=LANGUAGE_NAMES.get(language, language))


def targets_from(targets=None, max_iterations=None):
    """Explicit max_iterations > explicit targets > SEO_KEYWORD_MAX_ITERATIONS (0 = the ResearchTargets default)."""
    explicit = targets is not None
    targets = targets or ResearchTargets()
    iterations = max_iterations or (0 if explicit else setting_int('SEO_KEYWORD_MAX_ITERATIONS', empty_means_default=True))
    return replace(targets, max_iterations=iterations) if iterations else targets
