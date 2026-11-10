"""LocalShellCommandRunner: run commands directly with bash (used INSIDE the container).

Code running inside the sandbox container (docker_sandbox/container_phase_entrypoint.py) uses this runner, so the
clone and PR steps work unchanged whether they are driven from the host or from inside the container.
"""

import os
import subprocess
from pathlib import Path

from seo_agents.docker_sandbox.command_runners.command_result import CommandResult
from seo_agents.docker_sandbox.command_runners.command_runner import CommandRunner


class LocalShellCommandRunner(CommandRunner):
    def run(self, command, env=None):
        merged = dict(os.environ)
        for key, value in (env or {}).items():
            merged[key] = value
        proc = subprocess.run(["bash", "-c", command], capture_output=True, text=True, env=merged)
        return CommandResult(proc.stdout, proc.stderr, proc.returncode)

    def write(self, path, content):
        if isinstance(content, str):
            content = content.encode()
        dest = Path(path)
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(content)

    def read(self, path, max_bytes=None):
        with Path(path).open('rb') as stream:
            return stream.read() if max_bytes is None else stream.read(max_bytes)
