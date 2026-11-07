"""Readers for the keyword-provider environment switches and numbers (SEO_KEYWORD_* variables).

    provider_env_flag(name, default)    on/off switch: False only for '0', 'false', 'no', 'off' (any case)
    env_number(name, default, cast)     a number; an invalid value is logged and the default used
"""

from __future__ import annotations

import os

from seo_agents.shared.workflow_support.step_logger import log


def provider_env_flag(name, default=True):
    """Keyword-provider on/off reader: `default` when unset or blank, else False only for '0', 'false', 'no', 'off'
    (any case). Not the same rule as shared/config/environment_settings.lenient_env_flag; kept separate on purpose."""
    raw = os.getenv(name)
    if raw is None or raw.strip() == '':
        return default
    return raw.strip().lower() not in {'0', 'false', 'no', 'off'}


def env_number(name, default, cast=float):
    raw = os.getenv(name)
    if raw is None or raw.strip() == '':
        return default
    try:
        return cast(raw)
    except ValueError:
        log('keyword providers: ignoring invalid ' + name + '=' + repr(raw))
        return default
