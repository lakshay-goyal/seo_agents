"""Typed environment readers shared by the workflows, and .env loading for the stage CLIs."""

import os
from pathlib import Path

PROJECT_ENV_FILE = Path(__file__).resolve().parents[3] / '.env'


def env_flag(name, default=False):
    """True unless the variable is '0', '', 'false' or 'False'; `default` when unset."""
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
