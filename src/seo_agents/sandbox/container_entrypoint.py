"""Driver that runs INSIDE the sandbox container.

Started by the host in two separate phases so the GitHub token never coexists with repository code:

    python3 container_entrypoint.py analyze <github_url> [site_url]   # orchestrator.py pipeline; prints SEO_BUNDLE=<path>
    python3 container_entrypoint.py publish <github_url> <bundle>     # commit + PR;          prints SEO_PR_URL=<url>

`python3 container_entrypoint.py <github_url> [site_url]` still runs both phases in one process (local use).
"""

from dataclasses import dataclass
import json
import os
from pathlib import Path
import sys

sys.path.insert(0, "/opt/seo_agents/src")

from seo_agents.errors.error_handler import exit_on_error
from seo_agents.errors.exceptions import InvalidInputError
from seo_agents.runtime.step_logger import done, log, start
from seo_agents.verification.input_verifier import InputVerifier

PHASES = {"analyze", "publish"}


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


def analyze(github_url, site_url=None):
    """Clone, install, explore, keywords, on-page + technical, bundle: see seo_agents/orchestrator.py."""
    from seo_agents.orchestrator import run_pipeline

    state = run_pipeline(github_url, site_url)
    return state.bundle_path


def publish(github_url, bundle_path):
    from seo_agents.sandbox.runners.local_runner import LocalRunner
    from seo_agents.sandbox.git.pull_request import PullRequestPublisher

    bundle = json.loads(Path(bundle_path).read_text())
    with exit_on_error(InvalidInputError):
        InputVerifier().verify_bundle(bundle, github_url)
    log("open PR (" + str(len(bundle["files"])) + " files committed, " + str(len(bundle.get("excluded") or {}))
        + " left out)")
    return PullRequestPublisher().create(LocalRunner(), github_url, reports=bundle.get("reports") or {}, extra_files=bundle["files"],
                                         base_sha=bundle.get("sha"), summary=bundle.get("summary"),
                                         excluded=bundle.get("excluded"))


def main(argv=None):
    request = ContainerRequest.from_argv(sys.argv[1:] if argv is None else argv)
    verifier = InputVerifier()
    with exit_on_error(InvalidInputError):
        verifier.verify_container_request(request)
    begun = start("in-container " + request.phase)
    if request.phase == "publish":
        with exit_on_error(InvalidInputError):
            verifier.verify_bundle_argument(request)
        print("SEO_PR_URL=" + publish(request.github_url, request.argument), flush=True)
    else:
        site_url = request.argument or os.environ.get("SEO_SITE_URL") or None
        bundle = analyze(request.github_url, site_url)
        print("SEO_BUNDLE=" + bundle, flush=True)
        if request.phase == "all":
            print("SEO_PR_URL=" + publish(request.github_url, bundle), flush=True)
    done("in-container " + request.phase, begun)


if __name__ == "__main__":
    main()
