"""Environment checks: required variables and credentials are set, numeric settings are in range, and env entries
can be passed to `docker exec --env-file`."""

from seo_agents.shared.errors.exceptions import ConfigurationError, InvalidInputError
from seo_agents.utils.config import setting_text
from seo_agents.utils.env_config import CREDENTIAL_ENV_NAMES, credential_value

GITHUB_TOKEN_MISSING = "Set GITHUB_TOKEN in .env first (classic PAT with the `repo` scope)."


def credential_or_setting_text(name):
    """The value of credential `name` (utils/env_config.py) or of setting `name` as text (utils/config.py)."""
    return credential_value(name) if name in CREDENTIAL_ENV_NAMES else setting_text(name)


class EnvironmentVerifier:
    """Reads credentials and settings at call time (so .env loading and test patches are seen)."""

    def require(self, name, message, error=ConfigurationError):
        """The value of credential or setting `name`; raises `error(message)` when it is unset or empty."""
        value = credential_or_setting_text(name)
        if not value:
            raise error(message)
        return value

    def positive_int(self, name, value=None):
        """`value` when given, else int(setting `name`); ValueError('<name> must be a positive integer') when that is
        not an integer >= 1 (an empty override is not an integer).
        Plain ValueError on purpose: callers record its type name in error lists."""
        try:
            value = value or int(setting_text(name))
        except ValueError as error:
            raise ValueError(name + ' must be a positive integer') from error
        if value < 1:
            raise ValueError(name + ' must be a positive integer')
        return value

    def bounded_int(self, name, value, low, high):
        """`value` if given, else int(setting `name`); ValueError outside [low, high]."""
        value = int(setting_text(name)) if value is None else value
        if type(value) is not int or not low <= value <= high:
            raise ValueError(name + ' must be an integer from ' + str(low) + ' to ' + str(high))
        return value

    def forbid_flag(self, name, message, error=ConfigurationError):
        """Raise `error(message)` when setting `name` is '1' (a switch that rules the operation out)."""
        if setting_text(name) == '1':
            raise error(message)

    def require_flag(self, name, message, error=ConfigurationError):
        """Raise `error(message)` unless setting `name` is exactly '1' (an explicit opt-in switch)."""
        if setting_text(name) != '1':
            raise error(message)

    def verify_model_tier(self, tier, allow_large=False):
        """Tier 'large' only offline: allow_large=True or SEO_ALLOW_LARGE=1."""
        if tier == 'large' and not (allow_large or setting_text('SEO_ALLOW_LARGE') == '1'):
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
