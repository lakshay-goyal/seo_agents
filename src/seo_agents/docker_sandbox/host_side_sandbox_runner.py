"""HostSideSandboxRunner: from the host, prepare the sandbox container and run the pipeline inside it.

The host never clones the client repo. It only provisions the container (container_runtime_provisioner.py),
ships this package into it, and starts the driver (container_phase_entrypoint.py) in two separate `docker exec` phases:

1. `analyze` (clone + exploration): no GITHUB_TOKEN. Repository code that runs during an
   optional build runs as the unprivileged `seo-build` user with an allowlisted environment.
2. `publish` (commit + PR): only GITHUB_TOKEN; no repository code runs in this phase.

Both phases log into ONE agent run folder inside the container: they receive the same SEO_RUN_ID and
SEO_RUN_LOG_DIR (main.py chooses them), and `publish` gets nothing else about observability (no Langfuse keys, no
model key). When the phases are over, also after a failure, the folder is copied to the host
(container_run_folder_collector.py).
"""

import re
import shlex

from seo_agents.docker_sandbox.container_run_folder_collector import CONTAINER_RUN_LOG_DIR, ContainerRunFolderCollector
from seo_agents.docker_sandbox.container_runtime_provisioner import (BROWSERS_PATH, BUILD_USER, ensure_container_runtime,
                                                                     ensure_render_runtime, host_src_dir,
                                                                     render_runtime_requested)
from seo_agents.shared.errors.error_reporting import require_success
from seo_agents.shared.errors.exceptions import CommandFailedError
from seo_agents.shared.workflow_support.step_logger import done, log, start
from seo_agents.utils.config import setting_flag, setting_text

CONTAINER_SRC = "/opt/seo_agents/src"
SYNC_SUFFIXES = {'.py', '.md', '.json'}


def sync_sources(sandbox):
    """Copy every .py / .md / .json file of the host's src/ (and pyproject.toml) into the container."""
    begun = start("syncing sources into container")
    src = host_src_dir()
    count = 0
    for path in sorted(src.rglob("*")):
        if not path.is_file() or path.suffix not in SYNC_SUFFIXES or "__pycache__" in path.parts:
            continue
        dest = CONTAINER_SRC + "/" + str(path.relative_to(src))
        sandbox.write(dest, path.read_bytes())
        count = count + 1
    pyproject = src.parent / "pyproject.toml"
    if pyproject.is_file():
        sandbox.write("/opt/seo_agents/pyproject.toml", pyproject.read_bytes())
        count += 1
    done("syncing " + str(count) + " source files into container", begun)
    return count


SECRET_FOR_PUBLISH = ("GITHUB_TOKEN", "GH_TOKEN")
PUBLISH_KEYS = ("SEO_PR_COMMIT_FULL", "SEO_PR_COMMIT_BUDGET", "SEO_PR_BRANCH")
# What `publish` needs to append its events to the run log `analyze` started. Deliberately nothing more: no
# LANGFUSE_* and no model key, so the phase that holds the GitHub token holds no other credential.
RUN_LOG_KEYS_FOR_PUBLISH = ("SEO_RUN_ID", "SEO_RUN_LOG_DIR", "SEO_OBSERVABILITY", "SEO_RUN_LOG_CONSOLE")


def phase_environments(env):
    """(analyze_env, publish_env): the token reaches only the publish phase, and the publish phase gets only the
    token, the PR settings and the run-log settings."""
    analyze = {k: v for k, v in env.items() if k not in SECRET_FOR_PUBLISH}
    analyze.setdefault("PLAYWRIGHT_BROWSERS_PATH", BROWSERS_PATH)
    analyze.setdefault("SEO_BUILD_USER", BUILD_USER)
    publish = {k: env[k] for k in SECRET_FOR_PUBLISH + PUBLISH_KEYS + RUN_LOG_KEYS_FOR_PUBLISH if env.get(k)}
    return analyze, publish


def printed_marker_value(output, name):
    """The value of the `<name>=<value>` line a phase printed (SEO_BUNDLE / SEO_PR_URL), or None."""
    match = re.search(name + r"=(\S+)", output or "")
    return match.group(1) if match else None


def run_phase(sandbox, command, env, failed, missing, name):
    """Stream one container phase; returns the `<name>=<value>` marker it printed.

    CommandFailedError('<failed> failed (exit N); ...') when the phase exits non-zero,
    CommandFailedError('<missing> but no <name> found; ...') when it succeeds without printing the marker."""
    result = sandbox.run(shlex.join(command), env=env, stream=True)
    require_success(result, failed + " failed (exit " + str(result.exit_code) + "); see the streamed output above.")
    value = printed_marker_value(result.stdout, name)
    if not value:
        raise CommandFailedError(missing + " but no " + name + " found; see the streamed output above.", result)
    return value


def run_pipeline_in_sandbox(sandbox, github_url, env=None, site_url=None, run_folder_collector=None):
    """Provision, sync sources, run `analyze` then `publish` in the container, copy the agent run folder to the
    host (also when a phase failed); returns the reports PR URL."""
    begun = start("full pipeline in sandbox")
    env = dict(env or {})
    ensure_container_runtime(sandbox)
    if render_runtime_requested(env):
        ensure_render_runtime(sandbox)
    sync_sources(sandbox)
    try:
        pr_url = run_analyze_then_publish(sandbox, github_url, env, site_url)
    finally:
        collect_agent_run_folder(sandbox, env, run_folder_collector)
    done("full pipeline in sandbox", begun)
    return pr_url


def run_analyze_then_publish(sandbox, github_url, env, site_url=None):
    """The two container phases, each with its own environment; returns the reports PR URL."""
    driver = CONTAINER_SRC + "/seo_agents/docker_sandbox/container_phase_entrypoint.py"
    analyze_env, publish_env = phase_environments(env)
    log("running analysis inside the sandbox for " + github_url + " (no GitHub token in this phase)")
    command = ["python3", "-u", driver, "analyze", github_url] + ([site_url] if site_url else [])
    bundle = run_phase(sandbox, command, analyze_env, "Container analysis", "Analysis finished", "SEO_BUNDLE")
    log("publishing the PR (token-only phase)")
    command = ["python3", "-u", driver, "publish", github_url, bundle]
    return run_phase(sandbox, command, publish_env, "Container publish", "Pipeline finished", "SEO_PR_URL")


def collect_agent_run_folder(sandbox, env, collector=None):
    """Copy the run folder the phases wrote to the host; returns the host folder or None. Never raises.
    Nothing to do when the run has no id (SEO_RUN_ID) or logging is switched off (SEO_OBSERVABILITY=0)."""
    run_id = setting_text("SEO_RUN_ID", environment=env)
    if not run_id or not setting_flag("SEO_OBSERVABILITY", environment=env):
        return None
    collector = collector or ContainerRunFolderCollector(
        container_runs_dir=setting_text("SEO_RUN_LOG_DIR", environment=env) or CONTAINER_RUN_LOG_DIR)
    return collector.collect(sandbox, run_id)


class HostSideSandboxRunner:
    """Host side: prepare the container (runtime, sources), run analyze (no token) then publish (token only), and
    bring the agent run folder back to the host."""

    def __init__(self, run_folder_collector=None):
        self.run_folder_collector = run_folder_collector    # None: ContainerRunFolderCollector with its defaults

    def run(self, sandbox, github_url, env=None, site_url=None):
        """The reports PR URL."""
        return run_pipeline_in_sandbox(sandbox, github_url, env=env, site_url=site_url,
                                       run_folder_collector=self.run_folder_collector)
