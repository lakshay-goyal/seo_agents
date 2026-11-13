"""Credential-free environment for repository code: allowlisted env vars and the unprivileged build user.

Install, build and preview run untrusted repository code (postinstall scripts, build plugins), so they get only
allowlisted variables (`safe_env`: never tokens or API keys) and, when the driver runs as root, run as SEO_BUILD_USER.
"""

from __future__ import annotations

import os
from pathlib import Path
import re
from seo_agents.utils.config import setting_text

# ---------------------------------------------------------------- credential-free subprocess env
# Building/serving runs untrusted repository code (postinstall scripts, build plugins). Only these
# variables reach it; GITHUB_TOKEN, OPENROUTER_* and every other secret stay in the parent.
SAFE_ENV_KEYS = {'PATH', 'HOME', 'USER', 'LOGNAME', 'SHELL', 'LANG', 'LANGUAGE', 'TERM', 'TZ', 'TMPDIR', 'TEMP', 'TMP',
                 'NODE_ENV', 'NODE_OPTIONS', 'NVM_DIR', 'VOLTA_HOME', 'COREPACK_HOME', 'PNPM_HOME', 'BUN_INSTALL',
                 'GEM_HOME', 'GEM_PATH', 'BUNDLE_PATH', 'GOPATH', 'GOCACHE', 'GOROOT', 'PYTHONPATH',
                 'HTTP_PROXY', 'HTTPS_PROXY', 'NO_PROXY', 'http_proxy', 'https_proxy', 'no_proxy',
                 'SSL_CERT_FILE', 'SSL_CERT_DIR', 'NODE_EXTRA_CA_CERTS', 'PLAYWRIGHT_BROWSERS_PATH'}
SAFE_ENV_PREFIXES = ('LC_', 'XDG_')
SAFE_NPM_CONFIG = {'npm_config_cache', 'npm_config_registry', 'npm_config_prefix', 'npm_config_userconfig',
                   'npm_config_update_notifier', 'npm_config_fund', 'npm_config_audit', 'npm_config_loglevel'}
SECRET_NAME = re.compile(r'(?i)token|secret|passw|api[_-]?key|auth|credential|private|session|cookie')
BUILD_DEFAULTS = {'CI': '1', 'NEXT_TELEMETRY_DISABLED': '1', 'ASTRO_TELEMETRY_DISABLED': '1', 'NUXT_TELEMETRY_DISABLED': '1',
                  'GATSBY_TELEMETRY_DISABLED': '1', 'STORYBOOK_DISABLE_TELEMETRY': '1', 'DO_NOT_TRACK': '1',
                  'HUSKY': '0', 'ADBLOCK': '1', 'DISABLE_OPENCOLLECTIVE': '1', 'npm_config_update_notifier': 'false'}


def safe_env(extra=None, base=None):
    """Allowlisted environment for repository code: never tokens or API keys."""
    base = os.environ if base is None else base
    env = {}
    for key, value in base.items():
        allowed = (key in SAFE_ENV_KEYS or key.startswith(SAFE_ENV_PREFIXES) or key.endswith('_TELEMETRY_DISABLED')
                   or key in SAFE_NPM_CONFIG)
        if allowed and not SECRET_NAME.search(key):
            env[key] = value
    env.update(BUILD_DEFAULTS)
    for key, value in (extra or {}).items():
        if value is not None and not SECRET_NAME.search(key):
            env[key] = str(value)
    return env


def build_identity():
    """When running as root (sandbox container) and SEO_BUILD_USER exists, repository code runs as that
    unprivileged user: it then cannot read the driver's environment (/proc/<pid>/environ) or root files."""
    name = setting_text('SEO_BUILD_USER')
    if not name or not hasattr(os, 'geteuid') or os.geteuid() != 0:
        return None
    try:
        import pwd
        entry = pwd.getpwnam(name)
    except (ImportError, KeyError):
        return None
    return {'user': entry.pw_uid, 'group': entry.pw_gid, 'home': entry.pw_dir}


def hand_over(directory, identity):
    """Give the build user ownership of the checkout it must write into (node_modules, dist)."""
    if not identity:
        return
    for path in [Path(directory), *Path(directory).rglob('*')]:
        try:
            os.lchown(path, identity['user'], identity['group'])
        except OSError:
            pass


def popen_identity(identity):
    if not identity:
        return {}
    return {'user': identity['user'], 'group': identity['group'], 'extra_groups': []}
