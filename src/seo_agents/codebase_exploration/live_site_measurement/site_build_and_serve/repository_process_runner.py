"""Run repository commands safely: one process group per step, a timeout that kills the group, readiness polling.

    run_in_process_group()  one install/build step, credential-free env, killed as a group on timeout
    stop_process_group()    signal the whole session a server or build started, then reap it
    wait_for()              ready = a 2xx/3xx answer on a known route (an SSR crash page is not "up")
    free_port()             a free 127.0.0.1 port for a local server
"""

from __future__ import annotations

import os
import shutil
import socket
import subprocess
import time
from urllib.error import HTTPError
from urllib.request import urlopen

from seo_agents.codebase_exploration.live_site_measurement.site_build_and_serve.credential_free_environment import build_identity, popen_identity, safe_env


def run_in_process_group(command, cwd, timeout, log, env=None):
    """Run one install/build step in its own process group with a credential-free env.
    On timeout the whole group (npm -> node -> esbuild/workers) is killed, not only the parent."""
    executable = shutil.which(command[0])
    if not executable:
        log.append('missing tool: ' + command[0])
        return False
    began = time.time()
    identity = build_identity()
    extra = dict(env or {})
    if identity:
        extra['HOME'] = identity['home']
    try:
        process = subprocess.Popen(command, cwd=cwd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                                   env=safe_env(extra), start_new_session=True, **popen_identity(identity))
    except OSError as error:
        log.append(' '.join(command) + ': could not start: ' + type(error).__name__)
        return False
    try:
        stdout, stderr = process.communicate(timeout=timeout)
    except subprocess.TimeoutExpired:
        stop_process_group(process)
        try:
            process.communicate(timeout=5)  # drain and close the pipes
        except (subprocess.TimeoutExpired, ValueError, OSError):
            pass
        log.append(' '.join(command) + ': timeout after ' + str(timeout) + 's (process group killed)')
        return False
    log.append(' '.join(command) + ': exit ' + str(process.returncode) + ' in ' + str(round(time.time() - began)) + 's')
    if process.returncode:
        log.append((stderr or stdout or '')[-1500:])
    return process.returncode == 0


def stop_process_group(process):
    """npm/pnpm spawn the real server as a child: signal the whole session, then reap."""
    import signal
    try:
        os.killpg(process.pid, signal.SIGTERM)
    except (ProcessLookupError, PermissionError, AttributeError):
        process.terminate()
    try:
        process.wait(timeout=10)
    except subprocess.TimeoutExpired:
        try:
            os.killpg(process.pid, signal.SIGKILL)
        except (ProcessLookupError, PermissionError, AttributeError):
            process.kill()
        process.wait(timeout=5)


def wait_for(url, timeout=60, paths=('/',), process=None):
    """Ready = a 2xx/3xx answer on a known route. 4xx/5xx (e.g. an SSR crash page) is not "up"."""
    deadline = time.time() + timeout
    targets = [url.rstrip('/') + '/' + p.lstrip('/') for p in (paths or ('/',))]
    while time.time() < deadline:
        if process is not None and process.poll() is not None:
            return False  # the server exited: no point waiting
        for target in targets:
            try:
                with urlopen(target, timeout=3) as response:
                    if 200 <= response.status < 400:
                        return True
            except HTTPError as error:
                error.close()
                if 300 <= error.code < 400:
                    return True
            except Exception:  # noqa: BLE001 - refused/reset just means "not ready yet"
                pass
        time.sleep(0.5)
    return False


def free_port():
    with socket.socket() as sock:
        sock.bind(('127.0.0.1', 0))
        return sock.getsockname()[1]
