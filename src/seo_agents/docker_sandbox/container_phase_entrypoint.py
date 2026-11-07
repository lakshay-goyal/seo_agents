"""Driver that runs INSIDE the sandbox container: one handler per phase, chosen from PHASE_HANDLERS.

Started by the host (host_side_sandbox_runner.py) in two separate phases so the GitHub token never coexists with
repository code:

    python3 container_phase_entrypoint.py analyze <github_url> [site_url]  # seo_pipeline; prints SEO_BUNDLE=<path>
    python3 container_phase_entrypoint.py publish <github_url> <bundle>    # commit + PR;  prints SEO_PR_URL=<url>

`python3 container_phase_entrypoint.py <github_url> [site_url]` still runs both phases in one process (local use).
"""

from dataclasses import dataclass
import json
import os
from pathlib import Path
import sys

sys.path.insert(0, "/opt/seo_agents/src")

from seo_agents.shared.errors.error_reporting import exit_on_error
from seo_agents.shared.errors.exceptions import InvalidInputError
from seo_agents.shared.workflow_support.step_logger import done, log, start
from seo_agents.shared.precondition_verifiers.input_verifier import InputVerifier

PHASES = {"analyze", "publish"}  # phases named on the command line; no phase name means "all"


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
    site_url = request.argument or os.environ.get("SEO_SITE_URL") or None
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


def main(argv=None):
    request = ContainerRequest.from_argv(sys.argv[1:] if argv is None else argv)
    with exit_on_error(InvalidInputError):
        InputVerifier().verify_container_request(request)
    begun = start("in-container " + request.phase)
    PHASE_HANDLERS[request.phase](request)
    done("in-container " + request.phase, begun)


if __name__ == "__main__":
    main()
