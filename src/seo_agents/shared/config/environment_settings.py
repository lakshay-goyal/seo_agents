"""Typed environment readers shared by the workflows, and .env loading for the stage CLIs."""

import os
from pathlib import Path

PROJECT_ENV_FILE = Path(__file__).resolve().parents[4] / '.env'


def lenient_env_flag(name, default=False):
    """Lenient on/off reader: True unless the variable is '0', '', 'false' or 'False'; `default` when unset.

    Not the same rule as provider_env_flag (provider_env_settings.py) or strict_env_flag
    (seo_pipeline/seo_pipeline_orchestrator.py); each keeps its own semantics on purpose."""
    value = os.getenv(name)
    return default if value is None else value not in {'0', '', 'false', 'False'}


def load_env_files():
    """Load the project .env, then the nearest .env python-dotenv finds by searching upward
    (python-dotenv is optional)."""
    try:
        from dotenv import load_dotenv
        load_dotenv(PROJECT_ENV_FILE)
        load_dotenv()
    except ImportError:
        pass


def drop_blank_env(names=(), prefixes=()):
    """Remove variables set to '' whose name is in `names` or starts with one of `prefixes`:
    an empty .env entry means "use the default", not "use ''"."""
    for key in list(os.environ):
        if (key in names or key.startswith(prefixes)) and os.environ.get(key) == '':
            del os.environ[key]
