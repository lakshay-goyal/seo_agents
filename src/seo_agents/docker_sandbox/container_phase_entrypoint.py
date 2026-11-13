"""Driver that runs INSIDE the sandbox container: one handler per phase, chosen from PHASE_HANDLERS.

Started by the host (host_side_sandbox_runner.py) in two separate phases so the GitHub token never coexists with
repository code:

    python3 container_phase_entrypoint.py analyze <github_url> [site_url]  # seo_pipeline; prints SEO_BUNDLE=<path>
    python3 container_phase_entrypoint.py publish <github_url> <bundle>    # commit + PR;  prints SEO_PR_URL=<url>

`python3 container_phase_entrypoint.py <github_url> [site_url]` still runs both phases in one process (local use).

Every phase runs inside one observed run (agent_observability/agent_run_observability.py), so its steps, tool calls
and model calls are written to the agent run log. The host gives both phases the same SEO_RUN_ID and
SEO_RUN_LOG_DIR, so `publish` appends to the run log `analyze` started. A phase that fails is recorded as failed
in that log and then fails exactly as before (same exit code, same output).
"""

from dataclasses import dataclass
import json
from pathlib import Path
import sys

sys.path.insert(0, "/opt/seo_agents/src")

from seo_agents.shared.errors.error_reporting import exit_on_error
from seo_agents.shared.errors.exceptions import InvalidInputError
from seo_agents.shared.workflow_support.step_logger import done, log, start
from seo_agents.shared.precondition_verifiers.input_verifier import InputVerifier
from seo_agents.utils.config import setting_text

PHASES = {"analyze", "publish"}  # phases named on the command line; no phase name means "all"
RUN_NAME = "seo-pipeline"        # name of the run in the agent run log (and of its Langfuse trace)
ON_VALUES = {"1", "true", "yes"}


@dataclass
class ContainerRequest:
    """`[analyze|publish] <github_url> [site_url|bundle]`; phase 'all' runs analyze then publish in one process."""
    phase: str
    github_url: str | None
    argument: str | None  # analyze: site URL; publish: bundle path

    @classmethod
    def from_argv(cls, argv):
        argv = list(argv)
        phase = argv.pop(0) if argv and argv[0] in PHASES else "all"
        return cls(phase, argv[0] if argv else None, argv[1] if len(argv) > 1 else None)


def run_pipeline_and_get_bundle_path(github_url, site_url=None):
    """Clone, install, explore, keywords, on-page + technical, bundle: see seo_agents/seo_pipeline/seo_pipeline_orchestrator.py."""
    from seo_agents.seo_pipeline.seo_pipeline_orchestrator import run_pipeline

    state = run_pipeline(github_url, site_url)
    return state.bundle_path


def open_reports_pull_request(github_url, bundle_path):
    """Open the reports PR from the bundle `analyze` wrote; returns the PR URL."""
    from seo_agents.docker_sandbox.command_runners.command_runner_factory import CommandRunnerFactory
    from seo_agents.report_publishing.github_pull_request_publisher import GitHubPullRequestPublisher

    bundle = json.loads(Path(bundle_path).read_text())
    with exit_on_error(InvalidInputError):
        InputVerifier().verify_bundle(bundle, github_url)
    log("open PR (" + str(len(bundle["files"])) + " files committed, " + str(len(bundle.get("excluded") or {}))
        + " left out)")
    runner = CommandRunnerFactory().create("local")
    return GitHubPullRequestPublisher().create(runner, github_url, reports=bundle.get("reports") or {},
                                               extra_files=bundle["files"], base_sha=bundle.get("sha"),
                                               summary=bundle.get("summary"), excluded=bundle.get("excluded"))


# ---------------------------------------------------------------- one handler per phase
def run_analyze_phase(request):
    """`analyze`: run the pipeline and print SEO_BUNDLE=<path>; returns the bundle path."""
    site_url = request.argument or setting_text("SEO_SITE_URL") or None
    bundle = run_pipeline_and_get_bundle_path(request.github_url, site_url)
    print("SEO_BUNDLE=" + bundle, flush=True)
    return bundle


def run_publish_phase(request):
    """`publish`: open the PR from the bundle path given on the command line and print SEO_PR_URL=<url>."""
    with exit_on_error(InvalidInputError):
        InputVerifier().verify_bundle_argument(request)
    print("SEO_PR_URL=" + open_reports_pull_request(request.github_url, request.argument), flush=True)


def run_all_phases(request):
    """`all` (local use): analyze, then publish the bundle it wrote, in one process."""
    bundle = run_analyze_phase(request)
    print("SEO_PR_URL=" + open_reports_pull_request(request.github_url, bundle), flush=True)


PHASE_HANDLERS = {
    "analyze": run_analyze_phase,
    "publish": run_publish_phase,
    "all": run_all_phases,
}


# ---------------------------------------------------------------- the agent run log around a phase
def environment_flag_is_on(name):
    return (setting_text(name) or "").strip().lower() in ON_VALUES


def run_attributes(request):
    """Facts about this run recorded on its 'run' span (the attribute names of shared/observability/agent_run_event.py)."""
    attributes = {"github_url": request.github_url}
    if request.phase != "publish":   # publish only opens the PR; what was measured is decided in analyze
        attributes["site_url"] = request.argument or setting_text("SEO_SITE_URL") or None
        attributes["build"] = environment_flag_is_on("SEO_BUILD")
        attributes["render"] = environment_flag_is_on("SEO_RENDER")
    return attributes


def run_phase_inside_observed_run(request, observability=None):
    """Run the phase's handler with the agent run log switched on around it. An exception raised by the phase is
    recorded on the run and then raised again unchanged."""
    if observability is None:
        from seo_agents.agent_observability.agent_run_observability import AgentRunObservability
        observability = AgentRunObservability()
    with observability.observed_run(RUN_NAME, phase=request.phase, attributes=run_attributes(request)):
        PHASE_HANDLERS[request.phase](request)


def main(argv=None):
    request = ContainerRequest.from_argv(sys.argv[1:] if argv is None else argv)
    with exit_on_error(InvalidInputError):
        InputVerifier().verify_container_request(request)
    # START / DONE stay outside the observed run: the 'run' span itself is the phase in the run log
    begun = start("in-container " + request.phase)
    run_phase_inside_observed_run(request)
    done("in-container " + request.phase, begun)


if __name__ == "__main__":
    main()
