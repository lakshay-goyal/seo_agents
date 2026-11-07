"""Environment checks: required variables and credentials are set, numeric settings are in range, and env entries
can be passed to `docker exec --env-file`."""

import os

from seo_agents.shared.errors.exceptions import ConfigurationError, InvalidInputError

GITHUB_TOKEN_MISSING = "Set GITHUB_TOKEN in .env first (classic PAT with the `repo` scope)."


class EnvironmentVerifier:
    """Reads os.environ at call time (so .env loading and test patches are seen)."""

    def require(self, name, message, error=ConfigurationError):
        """The value of `name`; raises `error(message)` when it is unset or empty."""
        value = os.environ.get(name)
        if not value:
            raise error(message)
        return value

    def positive_int(self, name, default, value=None):
        """`value` when given, else int(env[name]) (`default` when unset); ValueError('<name> must be a positive
        integer') when that is not an integer >= 1 (an empty value is not an integer).
        Plain ValueError on purpose: callers record its type name in error lists."""
        try:
            value = value or int(os.environ.get(name, str(default)))
        except ValueError as error:
            raise ValueError(name + ' must be a positive integer') from error
        if value < 1:
            raise ValueError(name + ' must be a positive integer')
        return value

    def bounded_int(self, name, value, default, low, high):
        """`value` if given, else int(env[name] or default); ValueError outside [low, high]."""
        value = int(os.getenv(name, str(default))) if value is None else value
        if type(value) is not int or not low <= value <= high:
            raise ValueError(name + ' must be an integer from ' + str(low) + ' to ' + str(high))
        return value

    def forbid_flag(self, name, message, error=ConfigurationError):
        """Raise `error(message)` when `name` is set to '1' (a switch that rules the operation out)."""
        if os.getenv(name) == '1':
            raise error(message)

    def require_flag(self, name, message, error=ConfigurationError):
        """Raise `error(message)` unless `name` is set to exactly '1' (an explicit opt-in switch)."""
        if os.getenv(name) != '1':
            raise error(message)

    def verify_model_tier(self, tier, allow_large=False):
        """Tier 'large' only offline: allow_large=True or SEO_ALLOW_LARGE=1."""
        if tier == 'large' and not (allow_large or os.getenv('SEO_ALLOW_LARGE') == '1'):
            raise ValueError('Tier large models are offline-only; not used in the runtime path (set SEO_ALLOW_LARGE=1 offline)')

    def verify_reasoning_effort(self, effort, allowed):
        """The resolved effort (explicit, OPENROUTER_<TIER>_REASONING_EFFORT or OPENROUTER_REASONING_EFFORT) is known."""
        if effort not in allowed:
            raise ValueError('Invalid OPENROUTER_REASONING_EFFORT')

    def verify_spend_cap(self, spent, cap, provider, error):
        """A paid provider with SEO_KEYWORD_MAX_SPEND set (USD): raise `error` once the spend reaches the cap."""
        if cap is not None and spent >= cap:
            raise error(provider + ': SEO_KEYWORD_MAX_SPEND reached (' + format(spent, '.4f') + ' USD)')

    def require_credentials(self, available, provider, error):
        """A data provider built from env credentials: raise `error('<provider>: credentials not configured')`
        when they are missing (the caller records it as a provider failure)."""
        if not available:
            raise error(provider + ': credentials not configured')

    def github_token(self):
        """GITHUB_TOKEN (needed to fork, push and open the reports PR)."""
        return self.require("GITHUB_TOKEN", GITHUB_TOKEN_MISSING)

    def verify_env_file_entries(self, env):
        """Every KEY=VALUE line must survive an --env-file: no empty key, no '=' in a key, no newline in a value."""
        for key, value in env.items():
            value = "" if value is None else str(value)
            if "\n" in value or "\r" in value or "=" in key or not key:
                raise InvalidInputError("environment entry cannot be passed through --env-file: " + repr(key))
