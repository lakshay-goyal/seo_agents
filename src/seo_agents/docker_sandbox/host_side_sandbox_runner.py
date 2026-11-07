"""HostSideSandboxRunner: from the host, prepare the sandbox container and run the pipeline inside it.

The host never clones the client repo. It only provisions the container (container_runtime_provisioner.py),
ships this package into it, and starts the driver (container_phase_entrypoint.py) in two separate `docker exec` phases:

1. `analyze` (clone + exploration): no GITHUB_TOKEN. Repository code that runs during an
   optional build runs as the unprivileged `seo-build` user with an allowlisted environment.
2. `publish` (commit + PR): only GITHUB_TOKEN; no repository code runs in this phase.
"""

import re
import shlex

from seo_agents.docker_sandbox.container_runtime_provisioner import (BROWSERS_PATH, BUILD_USER, ensure_container_runtime,
                                                                     ensure_render_runtime, host_src_dir,
                                                                     render_runtime_requested)
from seo_agents.shared.errors.error_reporting import require_success
from seo_agents.shared.errors.exceptions import CommandFailedError
from seo_agents.shared.workflow_support.step_logger import done, log, start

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


def phase_environments(env):
    """(analyze_env, publish_env): the token reaches only the publish phase."""
    analyze = {k: v for k, v in env.items() if k not in SECRET_FOR_PUBLISH}
    analyze.setdefault("PLAYWRIGHT_BROWSERS_PATH", BROWSERS_PATH)
    analyze.setdefault("SEO_BUILD_USER", BUILD_USER)
    publish = {k: env[k] for k in SECRET_FOR_PUBLISH + PUBLISH_KEYS if env.get(k)}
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


def run_pipeline_in_sandbox(sandbox, github_url, env=None, site_url=None):
    """Provision, sync sources, run `analyze` then `publish` in the container; returns the reports PR URL."""
    begun = start("full pipeline in sandbox")
    env = dict(env or {})
    ensure_container_runtime(sandbox)
    if render_runtime_requested(env):
        ensure_render_runtime(sandbox)
    sync_sources(sandbox)
    driver = CONTAINER_SRC + "/seo_agents/docker_sandbox/container_phase_entrypoint.py"
    analyze_env, publish_env = phase_environments(env)
    log("running analysis inside the sandbox for " + github_url + " (no GitHub token in this phase)")
    command = ["python3", "-u", driver, "analyze", github_url] + ([site_url] if site_url else [])
    bundle = run_phase(sandbox, command, analyze_env, "Container analysis", "Analysis finished", "SEO_BUNDLE")
    log("publishing the PR (token-only phase)")
    command = ["python3", "-u", driver, "publish", github_url, bundle]
    pr_url = run_phase(sandbox, command, publish_env, "Container publish", "Pipeline finished", "SEO_PR_URL")
    done("full pipeline in sandbox", begun)
    return pr_url


class HostSideSandboxRunner:
    """Host side: prepare the container (runtime, sources) and run analyze (no token) then publish (token only)."""

    def run(self, sandbox, github_url, env=None, site_url=None):
        """The reports PR URL."""
        return run_pipeline_in_sandbox(sandbox, github_url, env=env, site_url=site_url)
