"""GitHubPullRequestPublisher: open the SEO reports PR on the client repo (the `publish` phase).

Runs inside the sandbox container with only the GitHub token: fork the client repo, commit the planned report files
(seo_reports/**, chosen by commit_budget_planner.py in the analyze phase) on a per-run branch, push to the fork and
open the PR (title and body from pull_request_body_renderer.py). Read create_pr() top to bottom:

    prepare_pr        validate inputs, scrub paths, choose branch / title / body (no side effects)
    ensure_checkout   git + gh available, the repository is cloned
    fork_and_base     fork (or reuse the fork), find the base branch
    commit_files      branch at the analysed commit, write + commit the files
    push_branch       push to the fork (token from the environment, never on the command line)
    open_or_reuse_pr  reuse the open PR for the branch or create one
"""

import json
import shlex

from seo_agents.codebase_exploration.deprecated_llm_category_extractors.report_contracts import validate_report
from seo_agents.codebase_exploration.deprecated_llm_category_extractors.legacy_report_file_names import REPORT_FILES
from seo_agents.report_publishing.pull_request_body_renderer import pull_request_body, pull_request_title
from seo_agents.report_publishing.report_path_scrubber import scrub_paths
from seo_agents.shared.errors.error_reporting import require_success
from seo_agents.shared.precondition_verifiers.environment_verifier import EnvironmentVerifier
from seo_agents.shared.precondition_verifiers.github_verifier import GitHubVerifier
from seo_agents.shared.precondition_verifiers.input_verifier import InputVerifier
from seo_agents.shared.workflow_support.step_logger import done, log, start
from seo_agents.utils.config import setting_text

PR_BRANCH_PREFIX = "seo-agents/"

GIT_USER_NAME = "seo-agents-bot"
GIT_USER_EMAIL = "seo-agents-bot@users.noreply.github.com"


def run_branch(sha=None, now=None):
    """Per-run branch name: seo-agents/<UTC yyyymmdd-HHMM>[-<sha7>]."""
    from datetime import datetime, timezone
    stamp = (now or datetime.now(timezone.utc)).strftime("%Y%m%d-%H%M")
    return PR_BRANCH_PREFIX + stamp + ("-" + sha[:7] if sha else "")


def split_github_url(github_url):
    GitHubVerifier().verify_repository_url(github_url)
    from seo_agents.docker_sandbox.git_repository_cloner import owner_repo, repo_folder
    owner, repo = owner_repo(github_url)
    return owner, repo, repo_folder(github_url)


def login_env():
    token = EnvironmentVerifier().github_token()
    return {"GITHUB_TOKEN": token, "GH_TOKEN": token}


def check_reports(reports, *, require_any=True):
    """Validate whichever category reports exist (report contracts are a codebase_exploration domain rule)."""
    reports = {} if reports is None else reports
    InputVerifier().verify_reports(reports, REPORT_FILES, require_any=require_any)
    for category, report in reports.items():
        validate_report(category, report)
    return reports


def run_or_fail(runner, env, command):
    result = runner.run(command, env=env)
    require_success(result, "FAILED: " + command + "\n", include_output=True)
    return result.stdout.strip()


def safe_relative(relative):
    return InputVerifier().verify_relative_path(relative)


def prepare_pr(github_url, reports=None, extra_files=None, *, base_sha=None, summary=None, branch=None, excluded=None):
    """Validate the inputs and decide what the PR contains (no git, gh or filesystem calls;
    reads SEO_PR_BRANCH and the clock for the default branch name).
    Returns {owner, repo, target, files, branch, title, body}."""
    owner, repo, target = split_github_url(github_url)
    extra_files = {safe_relative(path): content for path, content in (extra_files or {}).items()}
    reports = check_reports(reports, require_any=not extra_files)
    GitHubVerifier().verify_base_sha(base_sha)
    # Serialize every payload before any GitHub or filesystem mutation.
    payloads = {
        "seo_reports/onpage/" + REPORT_FILES[key]: json.dumps(report, indent=2, ensure_ascii=False, allow_nan=False) + "\n"
        for key, report in reports.items()
    }
    files = {path: scrub_paths(content, (target,)) for path, content in {**payloads, **extra_files}.items()}
    branch = branch or setting_text("SEO_PR_BRANCH") or run_branch(base_sha)
    GitHubVerifier().verify_branch(branch)
    title = pull_request_title(files)
    body = pull_request_body(base_sha, files, excluded or {}, summary)
    return {"owner": owner, "repo": repo, "target": target, "files": files, "branch": branch, "title": title,
            "body": body}


def ensure_checkout(runner, env, github_url, target):
    """git and gh are installed and `target` holds a clone of the repository."""
    q = shlex.quote
    run_or_fail(runner, env, "git --version")
    run_or_fail(runner, env, "gh --version || (apt-get update -qq && apt-get install -y -qq gh)")
    run_or_fail(runner, env, "test -d " + q(target + "/.git") + " || git clone --depth 1 -- " + q(github_url) + " " + q(target))
    log("checkout ready: " + target)


def fork_and_base(runner, env, owner, repo):
    """Fork the repository (an existing fork is fine: the result is not checked); returns (fork owner, base branch)."""
    q = shlex.quote
    runner.run("gh repo fork " + q(owner + "/" + repo) + " --clone=false", env=env)
    fork_owner = run_or_fail(runner, env, "gh api user -q .login")
    base = run_or_fail(runner, env, "gh api " + q("repos/" + owner + "/" + repo) + " -q .default_branch")
    log("forked as " + fork_owner + ", base branch " + base)
    return fork_owner, base


def commit_files(runner, env, plan, start_point):
    """New branch at `start_point`, write the planned files, commit them when anything changed."""
    q = shlex.quote
    q_target, branch = q(plan["target"]), plan["branch"]
    run_or_fail(runner, env, "cd " + q_target + " && git fetch origin -q && git checkout -B " + q(branch) + " " + q(start_point))
    run_or_fail(runner, env, "cd " + q_target + " && git config user.name " + q(GIT_USER_NAME) + " && git config user.email " + q(GIT_USER_EMAIL))
    log("branch ready: " + branch + " at " + start_point)

    added = []
    for relative, content in plan["files"].items():
        runner.write(plan["target"] + "/" + relative, content)
        added.append(relative)
    log("staged " + str(len(added)) + " report files")
    run_or_fail(runner, env, "cd " + q_target + " && git add -- " + " ".join(q(path) for path in added))
    if run_or_fail(runner, env, "cd " + q_target + " && git status --porcelain"):
        run_or_fail(runner, env, "cd " + q_target + " && git commit -q -m " + q(plan["title"]))
        log("committed " + str(len(added)) + " files")


def push_branch(runner, env, plan, fork_owner):
    """Push the branch to the fork; the token stays in the environment, never on the command line."""
    q = shlex.quote
    push_url = "https://x-access-token:${GITHUB_TOKEN}@github.com/" + fork_owner + "/" + plan["repo"] + ".git"
    # Double quotes so bash expands only ${GITHUB_TOKEN}; owner/repo are validated identifiers.
    GitHubVerifier().verify_login(fork_owner)
    run_or_fail(runner, env, "cd " + q(plan["target"]) + ' && git push "' + push_url + '" ' + q("HEAD:refs/heads/" + plan["branch"]))
    log("pushed branch " + plan["branch"])


def open_or_reuse_pr(runner, env, plan, fork_owner, base):
    """The URL of the open PR for this branch, or of a new one."""
    q = shlex.quote
    slug = q(plan["owner"] + "/" + plan["repo"])
    head = plan["branch"] if fork_owner == plan["owner"] else fork_owner + ":" + plan["branch"]
    already = run_or_fail(
        runner, env,
        "gh pr list --repo " + slug + " --head " + q(head) + " --json url -q " + q(".[0].url"),
    )
    if already and already != "null":
        log("PR already exists: " + already)
        return already
    pr_url = run_or_fail(
        runner, env,
        "gh pr create --repo " + slug + " --base " + q(base)
        + " --head " + q(head) + " --title " + q(plan["title"]) + " --body " + q(plan["body"]),
    )
    log("opened PR: " + pr_url)
    return pr_url


def create_pr(runner, github_url, reports=None, extra_files=None, *, base_sha=None, summary=None, branch=None,
              excluded=None):
    """reports: optional {category: report}; extra_files: {repo-relative path: text} already selected for commit.
    base_sha: the analysed commit (the PR is based on it). Each run pushes its own branch; nothing is force-pushed."""
    begun = start("PR on " + github_url)
    plan = prepare_pr(github_url, reports, extra_files, base_sha=base_sha, summary=summary, branch=branch,
                      excluded=excluded)
    env = login_env()
    log("target checkout: " + plan["target"])
    ensure_checkout(runner, env, github_url, plan["target"])
    fork_owner, base = fork_and_base(runner, env, plan["owner"], plan["repo"])
    commit_files(runner, env, plan, base_sha or ("origin/" + base))
    push_branch(runner, env, plan, fork_owner)
    pr_url = open_or_reuse_pr(runner, env, plan, fork_owner, base)
    done("PR on " + github_url, begun)
    return pr_url


class GitHubPullRequestPublisher:
    """Tool: commit the compact report files on a per-run branch and open (or update) the reports PR."""

    def create(self, runner, github_url, reports=None, extra_files=None, *, base_sha=None, summary=None, branch=None,
               excluded=None):
        return create_pr(runner, github_url, reports, extra_files, base_sha=base_sha, summary=summary, branch=branch,
                         excluded=excluded)
