"""Docker sandbox: one fresh, resource-limited container per run.

- Unique name per run (`seo-agents-<id>`), started with `--rm`, CPU/memory/PID limits and
  `no-new-privileges`, so concurrent runs never share state and nothing leaks between repos.
  `SEO_SANDBOX_REUSE=1` keeps one named container across runs (faster local iteration).
- Secrets never appear on a command line: `docker exec -e KEY=VALUE` is visible in the host
  process list, so environment values travel through a 0600 `--env-file` deleted right after.
"""

from functools import partial
import os
import subprocess
import sys
import tempfile
import uuid

from seo_agents.errors.error_handler import close_quietly, require_success
from seo_agents.errors.exceptions import CommandFailedError
from seo_agents.runtime.step_logger import done, log, start
from seo_agents.sandbox.runners.local_runner import CommandResult
from seo_agents.verification.environment_verifier import EnvironmentVerifier

IMAGE = "python:3.14-slim"
CONTAINER = "seo-agents-sandbox"  # only used with SEO_SANDBOX_REUSE=1
LIMITS = {"cpus": "SEO_SANDBOX_CPUS", "memory": "SEO_SANDBOX_MEMORY", "pids-limit": "SEO_SANDBOX_PIDS"}
DEFAULT_LIMITS = {"cpus": "4", "memory": "8g", "pids-limit": "4096"}


DockerResult = CommandResult


def write_env_file(env):
    """0600 temp file with KEY=VALUE lines; caller deletes it. Newlines in values are refused."""
    EnvironmentVerifier().verify_env_file_entries(env)
    handle, path = tempfile.mkstemp(prefix="seo-agents-env-", suffix=".env")
    try:
        os.fchmod(handle, 0o600)
        lines = [key + "=" + ("" if value is None else str(value)) for key, value in env.items()]
        os.write(handle, ("\n".join(lines) + "\n").encode())
    except BaseException:
        os.close(handle)
        os.unlink(path)
        raise
    os.close(handle)
    return path


class DockerSandbox:
    def __init__(self, container, *, ephemeral=False):
        self.container = container
        self.ephemeral = ephemeral

    def exec_command(self, command, env_file=None, user=None, interactive=False):
        cmd = ["docker", "exec"]
        if interactive:
            cmd.append("-i")
        if env_file:
            cmd += ["--env-file", env_file]
        if user:
            cmd += ["-u", user]
        return cmd + [self.container, "bash", "-c", command]

    def run(self, command, env=None, *, stream=False, user=None):
        env_file = write_env_file(env) if env else None
        try:
            cmd = self.exec_command(command, env_file=env_file, user=user)
            if stream:
                # One pipe preserves the order of progress and error messages and
                # avoids a full stderr pipe blocking the child while stdout is read.
                with subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                      text=True, bufsize=1) as proc:
                    output = []
                    try:
                        for line in proc.stdout:
                            sys.stdout.write(line)
                            sys.stdout.flush()
                            output.append(line)
                        return CommandResult(''.join(output), '', proc.wait())
                    except BaseException:
                        proc.terminate()
                        proc.wait()
                        raise
            proc = subprocess.run(cmd, capture_output=True, text=True)
            return CommandResult(proc.stdout, proc.stderr, proc.returncode)
        finally:
            if env_file:
                close_quietly(partial(os.unlink, env_file), ignore=OSError)

    def write(self, path, content):
        if isinstance(content, str):
            content = content.encode()
        # Stream bytes into the container; never stage source/report data on the host.
        writer = (
            "import pathlib, sys; dest = pathlib.Path(sys.argv[1]); "
            "dest.parent.mkdir(parents=True, exist_ok=True); "
            "dest.write_bytes(sys.stdin.buffer.read())"
        )
        subprocess.run(
            ["docker", "exec", "-i", self.container, "python3", "-c", writer, path],
            input=content,
            capture_output=True,
            check=True,
        )

    def close(self):
        """Remove a per-run container (no-op for the reusable named one)."""
        if self.ephemeral:
            run_docker(["docker", "rm", "-f", self.container])

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()


def run_docker(args):
    return subprocess.run(args, capture_output=True, text=True)


def limit_flags(env=None):
    env = os.environ if env is None else env
    flags = []
    for flag, variable in LIMITS.items():
        value = env.get(variable) or DEFAULT_LIMITS[flag]
        if value and value != "0":
            flags += ["--" + flag, value]
    return flags + ["--security-opt", "no-new-privileges"]


def run_command(name, *, reuse=False, env=None):
    command = ["docker", "run", "-d"]
    if not reuse:
        command.append("--rm")
    return command + ["--name", name, *limit_flags(env), IMAGE, "sleep", "infinity"]


def create_sandbox():
    begun = start("sandbox boot")
    reuse = os.environ.get("SEO_SANDBOX_REUSE", "0") == "1"
    name = CONTAINER if reuse else "seo-agents-" + uuid.uuid4().hex[:12]
    log("creating local Docker sandbox " + name + ("" if reuse else " (fresh, removed after the run)") + "...")
    running = run_docker(["docker", "ps", "-q", "-f", "name=^" + name + "$"]).stdout.strip() if reuse else ""
    if not running:
        if reuse:
            run_docker(["docker", "rm", "-f", name])
        proc = run_docker(run_command(name, reuse=reuse))
        require_success(CommandResult(proc.stdout, proc.stderr, proc.returncode),
                        "Could not start the container. Is Docker Desktop running?\n", include_output=True)
    sandbox = DockerSandbox(name, ephemeral=not reuse)
    try:
        ensure_git_tools(sandbox, name)
    except CommandFailedError:
        sandbox.close()  # do not leave a half-provisioned container behind
        raise
    done("sandbox boot", begun)
    return sandbox


def ensure_git_tools(sandbox, name):
    """git and gh inside the container (installed with apt when missing)."""
    if sandbox.run("command -v git >/dev/null && command -v gh >/dev/null").success:
        return
    install_begun = start("installing git/gh in container")
    result = sandbox.run("apt-get update -qq && apt-get install -y -qq git gh curl ca-certificates")
    require_success(result, "Tool install failed (exit " + str(result.exit_code) + ").\n", include_output=True,
                    hint='\nRe-run by hand to see the full error:\n'
                         + 'docker exec ' + name + ' bash -c "apt-get update && apt-get install -y git gh curl ca-certificates"')
    done("installing git/gh in container", install_begun)
