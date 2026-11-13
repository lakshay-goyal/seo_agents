"""LangfuseSettings: everything that connects the agent to a self-hosted Langfuse, read in one place.

Credentials (utils/env_config.py, from the .env file):
    LANGFUSE_PUBLIC_KEY           public key of the Langfuse project ('pk-lf-...')
    LANGFUSE_SECRET_KEY           secret key of the Langfuse project ('sk-lf-...')
                                  Langfuse stays off until BOTH keys are set.
Settings (utils/config.py; an environment variable of the same name overrides each):
    LANGFUSE_HOST                 where Langfuse runs (default http://localhost:3000). LANGFUSE_BASE_URL, the name the
                                  SDK prefers, is accepted too and wins when both are set.
    SEO_LANGFUSE                  '0' turns Langfuse off even when the keys are set (default on)
    LANGFUSE_TRACING_ENVIRONMENT  environment label shown in Langfuse (default 'local')
    LANGFUSE_RELEASE              optional version / git hash of the agent, shown in Langfuse
    LANGFUSE_TIMEOUT_SECONDS      seconds one request to Langfuse may take (default 5; the SDK's LANGFUSE_TIMEOUT is
                                  accepted too)

A missing or malformed variable never raises: Langfuse is an optional extra, so the result is "not configured" or
the default value.
"""

from dataclasses import dataclass, field
import re

from seo_agents.shared.observability.observability_settings import positive_int_or_default
from seo_agents.utils import config
from seo_agents.utils.config import setting_flag, setting_text
from seo_agents.utils.env_config import langfuse_public_key, langfuse_secret_key

DEFAULT_LANGFUSE_HOST = config.LANGFUSE_HOST
DEFAULT_TRACING_ENVIRONMENT = config.LANGFUSE_TRACING_ENVIRONMENT
DEFAULT_TIMEOUT_SECONDS = config.LANGFUSE_TIMEOUT

# What Langfuse accepts as an environment name: lowercase letters, digits, '-' and '_', at most 40 characters, not
# starting with 'langfuse' (the same rule as the SDK's propagation.py).
VALID_TRACING_ENVIRONMENT = re.compile(r'^(?!langfuse)[a-z0-9_-]{1,40}$')


def stripped(value):
    """The value without surrounding spaces; '' when the variable is not set."""
    return (value or '').strip()


def tracing_environment_or_default(value):
    """The environment label in the form Langfuse accepts, else DEFAULT_TRACING_ENVIRONMENT."""
    label = stripped(value).lower()
    return label if VALID_TRACING_ENVIRONMENT.match(label) else DEFAULT_TRACING_ENVIRONMENT


@dataclass(frozen=True)
class LangfuseSettings:
    public_key: str
    secret_key: str = field(repr=False)   # never shown when the settings are printed or logged
    host: str = DEFAULT_LANGFUSE_HOST     # base URL of the server, without a trailing '/'
    enabled: bool = True                  # False when SEO_LANGFUSE=0
    tracing_environment: str = DEFAULT_TRACING_ENVIRONMENT
    release: str | None = None
    timeout_seconds: int = DEFAULT_TIMEOUT_SECONDS

    @property
    def is_configured(self):
        """True when traces and scores can be sent: both keys are set and Langfuse was not switched off."""
        return self.enabled and bool(self.public_key) and bool(self.secret_key)

    @classmethod
    def from_environment(cls, environment=None):
        def setting(name):
            return setting_text(name, environment=environment)
        host = stripped(setting('LANGFUSE_BASE_URL')) or stripped(setting('LANGFUSE_HOST')) or DEFAULT_LANGFUSE_HOST
        timeout = setting('LANGFUSE_TIMEOUT_SECONDS') or setting('LANGFUSE_TIMEOUT')
        return cls(
            public_key=stripped(langfuse_public_key(environment)),
            secret_key=stripped(langfuse_secret_key(environment)),
            host=host.rstrip('/'),
            enabled=setting_flag('SEO_LANGFUSE', environment=environment),
            tracing_environment=tracing_environment_or_default(setting('LANGFUSE_TRACING_ENVIRONMENT')),
            release=stripped(setting('LANGFUSE_RELEASE')) or None,
            timeout_seconds=positive_int_or_default(timeout, DEFAULT_TIMEOUT_SECONDS))
