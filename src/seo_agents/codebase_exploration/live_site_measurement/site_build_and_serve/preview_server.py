"""Start the package's preview server (next start, vite preview, remix-serve, ...) and wait until it answers.

    PREVIEW_SERVER_FLAG_RULES_IN_PRIORITY_ORDER  which preview tool the script runs -> its port/host flags
                       (ordered rule chain: the first rule whose regex matches the script body wins)
    preview_command()  argv + env with each tool's own port/host flags (`next start -p`, `vite preview --port`)
    start_preview()    run it credential-free, wait for 2xx/3xx on a known route, else record a limitation
    known_routes()     routes that must answer: the base path (when set) and /
    log_tail()         the last lines of the preview log, quoted when the server never answered
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
import os
from pathlib import Path
import re
import subprocess
import tempfile

from seo_agents.codebase_exploration.live_site_measurement.site_build_and_serve.credential_free_environment import popen_identity, safe_env
from seo_agents.codebase_exploration.live_site_measurement.site_build_and_serve.package_managers import read_json
from seo_agents.codebase_exploration.live_site_measurement.site_build_and_serve.repository_process_runner import free_port, stop_process_group, wait_for
from seo_agents.codebase_exploration.live_site_measurement.site_build_and_serve.served_site import ServedSite
from seo_agents.shared.workflow_support.ordered_rule_chain import first_matching_rule


@dataclass(frozen=True)
class PreviewServerFlagRule:
    """One preview tool: how to recognise it in the package script body, and the port/host flags it takes.

    matches(script_body) -> truthy when the script runs this tool; result(port, host, script_body) -> extra argv."""

    name: str
    matches: Callable[[str], object]
    result: Callable[[int, str, str], list]


PREVIEW_SERVER_FLAG_RULES_IN_PRIORITY_ORDER = (
    PreviewServerFlagRule(
        'next start',
        matches=lambda body: re.search(r'\bnext\s+start\b', body),
        result=lambda port, host, body: ['-p', str(port), '-H', host]),
    PreviewServerFlagRule(
        'vite / vitepress preview',
        matches=lambda body: re.search(r'\b(?:vite|vitepress)\b[^&|;]*\bpreview\b', body),
        result=lambda port, host, body: ['--port', str(port), '--strictPort', '--host', host]),
    PreviewServerFlagRule(
        'astro preview',
        matches=lambda body: re.search(r'\bastro\s+preview\b', body),
        result=lambda port, host, body: ['--port', str(port), '--host', host]),
    PreviewServerFlagRule(
        'angular ng serve',
        matches=lambda body: re.search(r'\bng\s+serve\b', body),
        result=lambda port, host, body: ['--port', str(port), '--host', host]),
    PreviewServerFlagRule(
        'static file server (serve / sirv), not remix / nuxt / node',
        matches=lambda body: re.search(r'\b(?:serve|sirv)\b', body) and not re.search(r'\b(?:remix|nuxt|node)\b', body),
        result=lambda port, host, body: (['-l', str(port)] if re.search(r'(?:^|\s)serve\b', body)
                                         else ['--port', str(port), '--host', host])),
    PreviewServerFlagRule(
        'gatsby serve',
        matches=lambda body: re.search(r'\bgatsby\s+serve\b', body),
        result=lambda port, host, body: ['-p', str(port), '-H', host]),
)


def preview_command(manager, script_name, script_body, port):
    """Command + env to start a preview server on 127.0.0.1:port. Flags differ per tool
    (`next start -p/-H`, `vite preview --port --strictPort`, Remix/Nuxt/SvelteKit-node read PORT)."""
    body = script_body or ''
    host = '127.0.0.1'
    env = {'PORT': str(port), 'HOST': host, 'HOSTNAME': host, 'NITRO_PORT': str(port), 'NITRO_HOST': host,
           'NODE_ENV': 'production'}
    rule = first_matching_rule(PREVIEW_SERVER_FLAG_RULES_IN_PRIORITY_ORDER, body)
    # No rule: remix-serve, nuxt/nitro and node builds read PORT/HOST from the environment only.
    args = rule.result(port, host, body) if rule else []
    command = [manager, 'run', script_name]
    if args:
        # npm needs `--` to forward flags; pnpm/yarn/bun forward them directly (pnpm would pass a literal `--`).
        command += (['--'] if manager == 'npm' else []) + args
    return command, env


def log_tail(path, limit=1200):
    try:
        return Path(path).read_text(errors='ignore')[-limit:].strip()
    except OSError:
        return ''


def known_routes(fingerprint):
    paths = ['/']
    base_path = fingerprint.get('base_path')
    if isinstance(base_path, str) and base_path.startswith('/'):
        paths.insert(0, base_path)
    return paths


def start_preview(manager, preview, package_dir, fingerprint, identity, log, limitations):
    """Run the package's preview script and wait for it; None when it did not start or never answered
    (limitation recorded; the caller then falls back to source-only)."""
    port = free_port()
    scripts = read_json(package_dir / 'package.json').get('scripts') or {}
    argv, extra = preview_command(manager, preview, scripts.get(preview), port)
    log_file = tempfile.NamedTemporaryFile(prefix='seo-preview-', suffix='.log', delete=False)
    if identity:
        extra['HOME'] = identity['home']
    try:
        process = subprocess.Popen(argv, cwd=package_dir, stdout=log_file, stderr=subprocess.STDOUT,
                                   env=safe_env(extra), start_new_session=True, **popen_identity(identity))
    except OSError as error:
        log_file.close()
        limitations.append('Preview server could not start (' + type(error).__name__ + '); source-only mode.')
        return None
    log_file.close()
    base = f'http://127.0.0.1:{port}'
    if wait_for(base, 90, paths=known_routes(fingerprint), process=process):
        log.append(f'preview server `{" ".join(argv)}` on {base}')
        return ServedSite('preview', base, log=log, limitations=limitations, process=process)
    stop_process_group(process)
    tail = log_tail(log_file.name)
    limitations.append('Preview server did not answer 2xx/3xx within 90s; source-only mode.'
                       + (' Last output: ' + tail[-600:] if tail else ''))
    try:
        os.unlink(log_file.name)
    except OSError:
        pass
    return None
