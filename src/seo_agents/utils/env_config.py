"""Credentials: the API keys, tokens, passwords and account ids the agent reads from the environment (.env file).

Only credentials belong in the .env file; every other setting lives in utils/config.py. Each accessor below reads
the environment at CALL time (never an import-time copy), so loading .env late and patching os.environ in tests both
work. An accessor returns the value as written: None when the variable is not set, '' when it is set to nothing.
Every accessor takes `environment=` (a mapping) for code that reads a given environment instead of os.environ.

    CREDENTIAL_ENV_NAMES_BY_SERVICE   service -> the credential variables it needs
    CREDENTIAL_ENV_NAMES              every credential variable (the lines of .env.example)
    credential_value(name)            the value of one credential variable
    <service>_<credential>()          one accessor per credential, grouped by service below

The .env helpers of the stage command lines live here too: load_env_files() and drop_blank_env().

This module is a bottom layer: it imports only the standard library (and python-dotenv when it is installed).
"""

import os
from pathlib import Path

PROJECT_ENV_FILE = Path(__file__).resolve().parents[3] / '.env'

CREDENTIAL_ENV_NAMES_BY_SERVICE = {
    'OpenRouter (every model call)': ('OPENROUTER_API_KEY',),
    'GitHub (fork, push and open the reports PR)': ('GITHUB_TOKEN',),
    'LangSmith (optional LangChain tracing)': ('LANGSMITH_API_KEY',),
    'PageSpeed Insights (Lighthouse fallback for public URLs)': ('PAGESPEED_API_KEY',),
    'Chrome UX Report (real-user Web Vitals; falls back to PAGESPEED_API_KEY)': ('CRUX_API_KEY',),
    'DataForSEO (volume, difficulty, SERP, related / competitor keywords)': ('DATAFORSEO_LOGIN', 'DATAFORSEO_PASSWORD'),
    'Google Ads Keyword Planner (Ads volume, bids, ideas)': (
        'GOOGLE_ADS_DEVELOPER_TOKEN', 'GOOGLE_ADS_CLIENT_ID', 'GOOGLE_ADS_CLIENT_SECRET', 'GOOGLE_ADS_REFRESH_TOKEN',
        'GOOGLE_ADS_CUSTOMER_ID', 'GOOGLE_ADS_LOGIN_CUSTOMER_ID'),
    'Google Search Console (queries the site already gets impressions for)': (
        'GSC_CLIENT_ID', 'GSC_CLIENT_SECRET', 'GSC_REFRESH_TOKEN', 'GSC_SITE_URL'),
    'TypeSafe Jev (keyword judge; without it the judge is heuristic-only)': ('TYPESAFE_API_KEY',),
    'Hunter (publisher role addresses for off-page outreach)': ('HUNTER_API_KEY',),
    'Google Analytics 4 (referral sessions; the OAuth client falls back to GSC_*)': (
        'GA4_PROPERTY_ID', 'GA4_CLIENT_ID', 'GA4_CLIENT_SECRET', 'GA4_REFRESH_TOKEN'),
    'SMTP login for off-page `send` (local CLI only, never forwarded into the sandbox)': (
        'SEO_OFFPAGE_SMTP_USERNAME', 'SEO_OFFPAGE_SMTP_PASSWORD'),
    'Langfuse, self-hosted (tracing stays off until both keys are set)': ('LANGFUSE_PUBLIC_KEY', 'LANGFUSE_SECRET_KEY'),
}
CREDENTIAL_ENV_NAMES = tuple(name for names in CREDENTIAL_ENV_NAMES_BY_SERVICE.values() for name in names)


def credential_value(name, environment=None):
    """The value of credential variable `name` (None when unset). KeyError for a name that is not a credential."""
    if name not in CREDENTIAL_ENV_NAMES:
        raise KeyError('unknown credential ' + repr(name) + ' (add it to seo_agents/utils/env_config.py)')
    return (os.environ if environment is None else environment).get(name)


# ---------------------------------------------------------------- OpenRouter
def openrouter_api_key(environment=None):
    return credential_value('OPENROUTER_API_KEY', environment)


# ---------------------------------------------------------------- GitHub
def github_token(environment=None):
    return credential_value('GITHUB_TOKEN', environment)


# ---------------------------------------------------------------- LangSmith
def langsmith_api_key(environment=None):
    return credential_value('LANGSMITH_API_KEY', environment)


# ---------------------------------------------------------------- PageSpeed Insights and Chrome UX Report
def pagespeed_api_key(environment=None):
    return credential_value('PAGESPEED_API_KEY', environment)


def crux_api_key(environment=None):
    return credential_value('CRUX_API_KEY', environment)


# ---------------------------------------------------------------- DataForSEO
def dataforseo_login(environment=None):
    return credential_value('DATAFORSEO_LOGIN', environment)


def dataforseo_password(environment=None):
    return credential_value('DATAFORSEO_PASSWORD', environment)


# ---------------------------------------------------------------- Google Ads Keyword Planner
def google_ads_developer_token(environment=None):
    return credential_value('GOOGLE_ADS_DEVELOPER_TOKEN', environment)


def google_ads_client_id(environment=None):
    return credential_value('GOOGLE_ADS_CLIENT_ID', environment)


def google_ads_client_secret(environment=None):
    return credential_value('GOOGLE_ADS_CLIENT_SECRET', environment)


def google_ads_refresh_token(environment=None):
    return credential_value('GOOGLE_ADS_REFRESH_TOKEN', environment)


def google_ads_customer_id(environment=None):
    return credential_value('GOOGLE_ADS_CUSTOMER_ID', environment)


def google_ads_login_customer_id(environment=None):
    return credential_value('GOOGLE_ADS_LOGIN_CUSTOMER_ID', environment)


# ---------------------------------------------------------------- Google Search Console
def gsc_client_id(environment=None):
    return credential_value('GSC_CLIENT_ID', environment)


def gsc_client_secret(environment=None):
    return credential_value('GSC_CLIENT_SECRET', environment)


def gsc_refresh_token(environment=None):
    return credential_value('GSC_REFRESH_TOKEN', environment)


def gsc_site_url(environment=None):
    return credential_value('GSC_SITE_URL', environment)


# ---------------------------------------------------------------- TypeSafe Jev
def typesafe_api_key(environment=None):
    return credential_value('TYPESAFE_API_KEY', environment)


# ---------------------------------------------------------------- Hunter
def hunter_api_key(environment=None):
    return credential_value('HUNTER_API_KEY', environment)


# ---------------------------------------------------------------- Google Analytics 4
def ga4_property_id(environment=None):
    return credential_value('GA4_PROPERTY_ID', environment)


def ga4_client_id(environment=None):
    return credential_value('GA4_CLIENT_ID', environment)


def ga4_client_secret(environment=None):
    return credential_value('GA4_CLIENT_SECRET', environment)


def ga4_refresh_token(environment=None):
    return credential_value('GA4_REFRESH_TOKEN', environment)


# ---------------------------------------------------------------- SMTP login (off-page `send`)
def offpage_smtp_username(environment=None):
    return credential_value('SEO_OFFPAGE_SMTP_USERNAME', environment)


def offpage_smtp_password(environment=None):
    return credential_value('SEO_OFFPAGE_SMTP_PASSWORD', environment)


# ---------------------------------------------------------------- Langfuse
def langfuse_public_key(environment=None):
    return credential_value('LANGFUSE_PUBLIC_KEY', environment)


def langfuse_secret_key(environment=None):
    return credential_value('LANGFUSE_SECRET_KEY', environment)


# ---------------------------------------------------------------- .env loading for the stage command lines
def load_env_files():
    """Load the project .env, then the nearest .env python-dotenv finds by searching upward (python-dotenv is
    optional). Variables already set in the environment are never replaced."""
    try:
        from dotenv import load_dotenv
        load_dotenv(PROJECT_ENV_FILE)
        load_dotenv()
    except ImportError:
        pass


def drop_blank_env(names=(), prefixes=()):
    """Remove variables set to '' whose name is in `names` or starts with one of `prefixes`:
    an empty entry means "use the configured value", not "use ''"."""
    for key in list(os.environ):
        if (key in names or key.startswith(prefixes)) and os.environ.get(key) == '':
            del os.environ[key]
