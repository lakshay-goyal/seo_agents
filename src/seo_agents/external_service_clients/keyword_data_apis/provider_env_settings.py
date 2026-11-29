"""Lenient number reader for the provider and off-page settings (SEO_KEYWORD_*, SEO_OFFPAGE_*, SEO_CONTENT_*).

    env_number(name, cast)    the setting as a number; an empty override means the configured value, and an invalid
                              one is logged and the configured value used (a typo must not stop a run)

The values themselves live in utils/config.py; on / off switches are read with utils.config.setting_flag.
"""

from __future__ import annotations

from seo_agents.shared.workflow_support.step_logger import log
from seo_agents.utils.config import setting_default, setting_is_overridden, setting_text


def env_number(name, cast=float):
    """cast(override of `name`); the configured value (utils/config.py) when it is unset, blank or invalid."""
    default = setting_default(name)
    if not setting_is_overridden(name):
        return default
    raw = setting_text(name)
    if raw.strip() == '':
        return default
    try:
        return cast(raw)
    except ValueError:
        log('keyword providers: ignoring invalid ' + name + '=' + repr(raw))
        return default
