"""`seo-agents <github_url>`: clone the repository in a Docker sandbox, run the SEO pipeline and open a reports PR.

    main() -> GitHubVerifier + EnvironmentVerifier
           -> CommandRunnerFactory().create('docker')  (DockerContainerCommandRunner: a fresh container)
           -> HostSideSandboxRunner().run()
              -> inside the container: container_phase_entrypoint `analyze` (seo_pipeline_orchestrator.run_pipeline)
                 then `publish` (GitHubPullRequestPublisher opens the reports PR)

Exit codes (shared/errors/exit_codes.py): 0 = PR opened, 2 = invalid GitHub URL. A missing GITHUB_TOKEN raises
ConfigurationError; a sandbox failure raises CommandFailedError (both RuntimeError).
"""

import argparse
import os

from seo_agents.shared.errors.exit_codes import EXIT_OK
from seo_agents.shared.errors.error_reporting import reject_input
from seo_agents.docker_sandbox.host_side_sandbox_runner import HostSideSandboxRunner
from seo_agents.docker_sandbox.command_runners.command_runner_factory import CommandRunnerFactory
from seo_agents.shared.workflow_support.step_logger import done, log, start
from seo_agents.shared.precondition_verifiers.environment_verifier import EnvironmentVerifier
from seo_agents.shared.precondition_verifiers.github_verifier import GitHubVerifier

DEFAULT_REPO = "https://github.com/lakshay-goyal/my-portfolio"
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
)
# Whole families forwarded by prefix (tracing, on-page + keyword stage settings, keyword data providers, Jev judge).
FORWARDED_PREFIXES = ("LANGSMITH_", "SEO_ONPAGE_", "SEO_KEYWORD_", "SEO_WEB_VITALS_", "DATAFORSEO_", "GOOGLE_ADS_", "GSC_", "TYPESAFE_",
                      "SEO_OFFPAGE_", "GA4_", "HUNTER_")
# Never forwarded: the pipeline only PREPARES outreach; sending is a local, human CLI action (off_page_seo send).
NEVER_FORWARDED_PREFIXES = ("SEO_OFFPAGE_SMTP_", "SEO_OFFPAGE_SEND_ENABLED")


def forward_env(overrides=None):
    env = {"GITHUB_TOKEN": os.environ["GITHUB_TOKEN"]}
    for key in FORWARDED_ENV:
        value = os.environ.get(key)
        if value:
            env[key] = value
    for key, value in os.environ.items():
        if key.startswith(FORWARDED_PREFIXES) and not key.startswith(NEVER_FORWARDED_PREFIXES) and value:
            env[key] = value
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
