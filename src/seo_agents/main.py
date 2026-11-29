"""`seo-agents <github_url>`: clone the repository in a Docker sandbox, run the SEO pipeline and open a reports PR.

    main() -> GitHubVerifier + EnvironmentVerifier
           -> CommandRunnerFactory().create('docker')  (DockerContainerCommandRunner: a fresh container)
           -> HostSideSandboxRunner().run()
              -> inside the container: container_phase_entrypoint `analyze` (seo_pipeline_orchestrator.run_pipeline)
                 then `publish` (GitHubPullRequestPublisher opens the reports PR)
              -> the agent run folder (run log, evaluation report) is copied to ./seo_agent_runs/<run id>/

One run, one id: forward_env() picks the run id (SEO_RUN_ID, or a new one) and passes it to the container, so both phases
write into one run folder and one Langfuse trace. The host itself keeps no run log; it only starts the sandbox.

Exit codes (shared/errors/exit_codes.py): 0 = PR opened, 2 = invalid GitHub URL. A missing GITHUB_TOKEN raises
ConfigurationError; a sandbox failure raises CommandFailedError (both RuntimeError).
"""

import argparse
import os

from seo_agents.shared.errors.exit_codes import EXIT_OK
from seo_agents.shared.errors.error_reporting import reject_input
from seo_agents.shared.observability.agent_run_logger import new_run_id
from seo_agents.docker_sandbox.container_host_access import url_reachable_from_container
from seo_agents.docker_sandbox.container_run_folder_collector import CONTAINER_RUN_LOG_DIR
from seo_agents.docker_sandbox.host_side_sandbox_runner import HostSideSandboxRunner
from seo_agents.docker_sandbox.command_runners.command_runner_factory import CommandRunnerFactory
from seo_agents.shared.workflow_support.step_logger import done, log, start
from seo_agents.shared.precondition_verifiers.environment_verifier import EnvironmentVerifier
from seo_agents.shared.precondition_verifiers.github_verifier import GitHubVerifier
from seo_agents.utils import config
from seo_agents.utils.config import setting_text
from seo_agents.utils.env_config import langfuse_public_key

DEFAULT_REPO = "https://github.com/lakshay-goyal/my-portfolio"
# What reaches the container: the credentials (utils/env_config.py) and every setting override (utils/config.py) that
# is set to a non-empty value in this shell. A setting that is not overridden is not forwarded: the container reads
# the same utils/config.py value.
FORWARDED_ENV = (
    "OPENROUTER_API_KEY", "OPENROUTER_MODEL", "OPENROUTER_BASE_URL", "OPENROUTER_MAX_TOKENS",
    "OPENROUTER_REASONING_EFFORT", "OPENROUTER_SMALL_MODEL", "OPENROUTER_MID_MODEL",
    "SEO_MAX_DISCOVERY_ROUNDS", "SEO_NO_LLM", "SEO_EXPLORATION_MODE",
    "SEO_SITE_URL", "SEO_RENDER", "SEO_BUILD", "SEO_RUN_LLM_AGENTS", "SEO_LIGHTHOUSE",
    "PAGESPEED_API_KEY", "CRUX_API_KEY", "SEO_TRACE",
    # site model orchestrator, gap workers and the legacy LLM harness
    "SEO_MAX_PAGES", "SEO_MEASURE_WORKERS", "SEO_CHECK_LINKS", "SEO_EXTERNAL_LINK_SAMPLE",
    "SEO_LIGHTHOUSE_RUNS", "SEO_LIGHTHOUSE_MAX_PAGES", "SEO_GAP_WORKERS", "SEO_GAP_CONCURRENCY",
    "SEO_GAP_MAX_TASKS", "SEO_TOPIC_MAX_PAGES", "SEO_EEAT_MAX_PAGES", "SEO_MODEL_PRICES",
    "SEO_REPAIR_ROUNDS", "SEO_MAX_TOOL_CALLS", "SEO_AGENT_CONCURRENCY",
    "SEO_MEASURE_PREBUILT", "SEO_MAX_CRAWL_DEPTH", "SEO_ADAPTER_CACHE", "SEO_GAP_CACHE", "OPENROUTER_HAIKU_MODEL",
    "SEO_INSTRUMENT", "SEO_LIGHTHOUSE_CONCURRENCY", "SEO_RENDER_BROWSERS",
    "SEO_PR_COMMIT_FULL", "SEO_PR_COMMIT_BUDGET", "SEO_PR_BRANCH", "KEYWORD_SITE_AUTHORITY",
    # the agent run log and Langfuse on / off switches
    "SEO_OBSERVABILITY", "SEO_LANGFUSE",
)
# Whole families forwarded by prefix (tracing, on-page + keyword stage settings, keyword data providers, Jev judge,
# the run log settings SEO_RUN_LOG_*, the evaluation settings SEO_EVALS / SEO_EVAL_*, and Langfuse).
FORWARDED_PREFIXES = ("LANGSMITH_", "SEO_ONPAGE_", "SEO_KEYWORD_", "SEO_WEB_VITALS_", "DATAFORSEO_", "GOOGLE_ADS_", "GSC_", "TYPESAFE_",
                      "SEO_OFFPAGE_", "GA4_", "HUNTER_", "SEO_RUN_LOG_", "SEO_EVAL", "LANGFUSE_")
# Never forwarded: the pipeline only PREPARES outreach; sending is a local, human CLI action (off_page_seo send).
NEVER_FORWARDED_PREFIXES = ("SEO_OFFPAGE_SMTP_", "SEO_OFFPAGE_SEND_ENABLED")

# The variables that hold the Langfuse address (the SDK prefers the first), and the address used when neither is
# set (LANGFUSE_HOST in utils/config.py, also DEFAULT_LANGFUSE_HOST of external_service_clients/langfuse_tracing/).
LANGFUSE_URL_VARIABLES = ("LANGFUSE_BASE_URL", "LANGFUSE_HOST")
DEFAULT_LANGFUSE_URL = config.LANGFUSE_HOST


def run_id_for_this_run(environment=None):
    """The id every part of this run logs under: SEO_RUN_ID when the caller already chose one, else a new id."""
    return (setting_text("SEO_RUN_ID", environment=environment) or "").strip() or new_run_id()


def run_log_environment_for_container(environment=None):
    """What makes both container phases write ONE run folder: the run id, and the folder as the container sees it
    (the host's own SEO_RUN_LOG_DIR is a host path and means nothing inside the container)."""
    return {"SEO_RUN_ID": run_id_for_this_run(environment), "SEO_RUN_LOG_DIR": CONTAINER_RUN_LOG_DIR}


def langfuse_environment_for_container(forwarded):
    """The Langfuse address as the container must see it. Langfuse runs on the host; inside the container
    `localhost` is the container itself, so a localhost address becomes host.docker.internal (same scheme and
    port). When the keys are forwarded without an address, the default address is passed in that form too."""
    addresses = {name: url_reachable_from_container(forwarded[name]) for name in LANGFUSE_URL_VARIABLES
                 if forwarded.get(name)}
    if not addresses and langfuse_public_key(forwarded):
        addresses["LANGFUSE_HOST"] = url_reachable_from_container(DEFAULT_LANGFUSE_URL)
    return addresses


def forward_env(overrides=None):
    """The environment of the container phases: the token, the allowed settings of this shell, the run id and
    log folder of this run, and the CLI flags."""
    env = {"GITHUB_TOKEN": EnvironmentVerifier().github_token()}
    for key in FORWARDED_ENV:
        value = os.environ.get(key)
        if value:
            env[key] = value
    for key, value in os.environ.items():
        if key.startswith(FORWARDED_PREFIXES) and not key.startswith(NEVER_FORWARDED_PREFIXES) and value:
            env[key] = value
    env.update(run_log_environment_for_container())
    env.update(langfuse_environment_for_container(env))
    for key, value in (overrides or {}).items():
        if value is not None:
            env[key] = value
    return env


def parse_args(argv=None):
    parser = argparse.ArgumentParser(prog="seo-agents",
                                     description="Explore a GitHub website repository for SEO and open a reports PR.")
    parser.add_argument("github_url", nargs="?", help="https://github.com/<owner>/<repo>")
    parser.add_argument("--site-url", help="Deployed/preview origin to measure (rendered DOM, Lighthouse, links)")
    parser.add_argument("--render", action="store_true", help="Provision Playwright/Lighthouse and render pages")
    parser.add_argument("--build", action="store_true", help="Install, build and serve the repository in the sandbox")
    parser.add_argument("--llm-agents", action="store_true",
                        help="Also run the 7 legacy LLM category extractors (off by default; the site model covers them)")
    parser.add_argument("--no-llm-agents", action="store_true", help=argparse.SUPPRESS)  # kept for old invocations
    return parser.parse_args(argv)


def repository_url(args):
    """The repository to analyse: the CLI argument, else DEFAULT_REPO (with a notice)."""
    if args.github_url:
        return args.github_url
    log("notice: no repository given; using default " + DEFAULT_REPO)
    return DEFAULT_REPO


def stage_overrides(args):
    """CLI flags forwarded to the container as environment variables (None = not set)."""
    return {"SEO_SITE_URL": args.site_url,
            "SEO_RENDER": "1" if args.render else None,
            "SEO_BUILD": "1" if args.build else None,
            "SEO_RUN_LLM_AGENTS": "1" if args.llm_agents else "0" if args.no_llm_agents else None}


def run_in_sandbox(github_url, args):
    """Boot a fresh sandbox, run analyze + publish inside it, always remove it; returns the PR URL."""
    overrides = stage_overrides(args)
    sandbox = CommandRunnerFactory().create("docker")
    try:
        return HostSideSandboxRunner().run(sandbox, github_url, env=forward_env(overrides), site_url=args.site_url)
    finally:
        sandbox.close()


def main(argv=None):
    args = parse_args(argv)
    begun = start("seo-agents run")
    github_url = repository_url(args)
    if not GitHubVerifier().is_valid(github_url):
        return reject_input("not a valid GitHub URL: " + github_url)
    EnvironmentVerifier().github_token()

    pr_url = run_in_sandbox(github_url, args)
    log("result: " + pr_url)
    done("seo-agents run", begun)
    return EXIT_OK


if __name__ == "__main__":
    raise SystemExit(main())
