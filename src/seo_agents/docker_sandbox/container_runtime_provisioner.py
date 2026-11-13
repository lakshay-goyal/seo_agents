"""Provision the sandbox container's runtime: Python dependencies, the build user and (optionally) render tools.

    project_dependencies()      `[project].dependencies` from pyproject.toml (PIP_DEPS)
    ensure_container_runtime()  pip install PIP_DEPS + create the unprivileged build user (once per container)
    render_runtime_requested()  SEO_RENDER / SEO_BUILD asks for the render runtime
    ensure_render_runtime()     node/npm, Playwright + Chromium, Lighthouse (best effort, never fails the run)

A marker file inside the container records each finished provisioning, so a reused container is not provisioned twice.
"""

import shlex
import tomllib
from pathlib import Path

from seo_agents.shared.errors.error_reporting import require_success
from seo_agents.shared.workflow_support.step_logger import done, log, start
from seo_agents.utils.config import setting_text

RUNTIME_MARKER = "/opt/seo_agents/.runtime_ready_agents_v4"   # bump when [project].dependencies change (v4: langfuse)
RENDER_MARKER = "/opt/seo_agents/.runtime_ready_render_v1"


def host_src_dir():
    """The host's `src/` folder (the one holding the seo_agents package)."""
    return Path(__file__).resolve().parents[2]


def project_dependencies(pyproject=None):
    """`[project].dependencies` from pyproject.toml: the single source of truth for the container."""
    path = Path(pyproject) if pyproject else host_src_dir().parent / "pyproject.toml"
    with path.open("rb") as stream:
        return list(tomllib.load(stream)["project"]["dependencies"])


PIP_DEPS = project_dependencies()

# Best-effort optional runtime for building, rendering and Lighthouse. Each step may fail
# (e.g. no network for apt/npm); the pipeline then falls back to source-only lenses.
BROWSERS_PATH = "/opt/ms-playwright"
BUILD_USER = "seo-build"
RENDER_STEPS = [
    ("system packages (node, npm)", "apt-get update -qq && apt-get install -y -qq nodejs npm"),
    ("playwright python package", shlex.join(["python3", "-m", "pip", "install", "--quiet", "--break-system-packages", "playwright>=1.48"])),
    ("chromium for playwright", "PLAYWRIGHT_BROWSERS_PATH=" + BROWSERS_PATH + " python3 -m playwright install --with-deps chromium"),
    # Pinned major by Node version: Lighthouse 13 needs Node >= 22.19 (Debian's nodejs is 20), Lighthouse 12 runs on
    # Node 18+. The report parser reads both (13 replaced many audits with "insight" audits).
    ("lighthouse CLI", "if node -e " + shlex.quote("const [a, b] = process.versions.node.split('.').map(Number); "
                                                    "process.exit(a > 22 || (a === 22 && b >= 19) ? 0 : 1)")
                       + "; then npm install -g --silent lighthouse@13; else npm install -g --silent lighthouse@12; fi"),
]


def ensure_container_runtime(sandbox):
    if sandbox.run("test -f " + RUNTIME_MARKER).success:
        log("container runtime already provisioned.")
        return
    begun = start("provisioning container runtime (pip install)")
    result = sandbox.run(shlex.join([
        "python3", "-m", "pip", "install", "--quiet", "--break-system-packages", *PIP_DEPS,
    ]))
    require_success(result, "pip install failed:\n", include_output=True)
    # Unprivileged identity for install/build/preview of untrusted repository code.
    sandbox.run("id -u " + BUILD_USER + " >/dev/null 2>&1 || useradd -m -s /bin/bash " + BUILD_USER)
    sandbox.run("mkdir -p /opt/seo_agents && touch " + RUNTIME_MARKER)
    done("provisioning container runtime (pip install)", begun)


def render_runtime_requested(env=None):
    return any(str(setting_text(key, environment=env)).lower() in {'1', 'true', 'yes'}
               for key in ('SEO_RENDER', 'SEO_BUILD'))


def ensure_render_runtime(sandbox):
    """Install node/npm, Playwright + Chromium and Lighthouse. Never fails the run."""
    if sandbox.run("test -f " + RENDER_MARKER).success:
        log("render runtime already provisioned.")
        return True
    begun = start("provisioning render runtime (node, playwright, lighthouse)")
    ok = True
    for label, command in RENDER_STEPS:
        result = sandbox.run(command)
        if not result.success:
            ok = False
            log("WARNING: render runtime step failed (" + label + "); continuing with reduced lenses: "
                + (result.stderr or result.stdout or '')[-400:].strip())
    if ok:
        sandbox.run("mkdir -p /opt/seo_agents && touch " + RENDER_MARKER)
    done("provisioning render runtime", begun)
    return ok
