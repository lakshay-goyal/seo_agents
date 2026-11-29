"""DockerContainerCommandRunner: run commands from the host inside one fresh, resource-limited Docker container.

- Unique name per run (`seo-agents-<id>`), started with `--rm`, CPU/memory/PID limits and
  `no-new-privileges`, so concurrent runs never share state and nothing leaks between repos.
  `SEO_SANDBOX_REUSE=1` keeps one named container across runs (faster local iteration; the choice is made by
  command_runner_factory.py, which calls start_docker_container()).
- The container can reach services on the host (a self-hosted Langfuse) under the name `host.docker.internal`
  (container_host_access.py explains the `--add-host` flag).
- Secrets never appear on a command line: `docker exec -e KEY=VALUE` is visible in the host
  process list, so environment values travel through a 0600 `--env-file` deleted right after.
"""

from functools import partial
import os
import subprocess
import sys
import tempfile

from seo_agents.shared.errors.error_reporting import close_quietly, require_success
from seo_agents.shared.errors.exceptions import CommandFailedError
from seo_agents.shared.workflow_support.step_logger import done, log, start
from seo_agents.docker_sandbox.command_runners.command_result import CommandResult
from seo_agents.docker_sandbox.command_runners.command_runner import CommandRunner
from seo_agents.docker_sandbox.container_host_access import DOCKER_RUN_HOST_GATEWAY_FLAG
from seo_agents.shared.precondition_verifiers.environment_verifier import EnvironmentVerifier
from seo_agents.utils.config import setting_text

IMAGE = "python:3.14-slim"
REUSABLE_CONTAINER_NAME = "seo-agents-sandbox"  # only used with SEO_SANDBOX_REUSE=1
# `docker run` flag -> the setting with its limit (utils/config.py).
CONTAINER_RESOURCE_LIMIT_ENV_VARS = {"cpus": "SEO_SANDBOX_CPUS", "memory": "SEO_SANDBOX_MEMORY", "pids-limit": "SEO_SANDBOX_PIDS"}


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


class DockerContainerCommandRunner(CommandRunner):
    """Runs every command with `docker exec` inside one container; close() removes a per-run container."""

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

    def read(self, path, max_bytes=None):
        # `head -c` stops after max_bytes: the file belongs to a container that ran untrusted code, so the host never
        # reads more of it than the caller asked for.
        command = ["cat", "--", path] if max_bytes is None else ["head", "-c", str(int(max_bytes)), "--", path]
        proc = subprocess.run(["docker", "exec", self.container, *command], capture_output=True, check=True)
        return proc.stdout

    def close(self):
        """Remove a per-run container (no-op for the reusable named one)."""
        if self.ephemeral:
            run_docker(["docker", "rm", "-f", self.container])



def run_docker(args):
    """Run one `docker ...` command on the host and capture its output."""
    return subprocess.run(args, capture_output=True, text=True)


def limit_flags(env=None):
    """`docker run` resource limits (SEO_SANDBOX_CPUS / _MEMORY / _PIDS, '0' = no limit) + no-new-privileges."""
    flags = []
    for flag, variable in CONTAINER_RESOURCE_LIMIT_ENV_VARS.items():
        value = setting_text(variable, empty_means_default=True, environment=env)
        if value and value != "0":
            flags += ["--" + flag, value]
    return flags + ["--security-opt", "no-new-privileges"]


def docker_run_command(name, *, reuse=False, env=None):
    """The `docker run` command that starts an idle container (`--rm` unless it is the reusable one)."""
    command = ["docker", "run", "-d"]
    if not reuse:
        command.append("--rm")
    return command + ["--name", name, *limit_flags(env), DOCKER_RUN_HOST_GATEWAY_FLAG, IMAGE, "sleep", "infinity"]


def start_docker_container(name, *, reuse=False):
    """Start (or, with reuse, find) the container `name`, make sure git/gh are installed; returns its runner."""
    begun = start("sandbox boot")
    log("creating local Docker sandbox " + name + ("" if reuse else " (fresh, removed after the run)") + "...")
    running = run_docker(["docker", "ps", "-q", "-f", "name=^" + name + "$"]).stdout.strip() if reuse else ""
    if not running:
        if reuse:
            run_docker(["docker", "rm", "-f", name])
        proc = run_docker(docker_run_command(name, reuse=reuse))
        require_success(CommandResult(proc.stdout, proc.stderr, proc.returncode),
                        "Could not start the container. Is Docker Desktop running?\n", include_output=True)
    sandbox = DockerContainerCommandRunner(name, ephemeral=not reuse)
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
