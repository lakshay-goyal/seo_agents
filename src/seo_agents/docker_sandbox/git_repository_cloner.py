"""GitRepositoryCloner: pipeline step 1, a fresh shallow clone of the client's GitHub repository.

Every run clones fresh into a directory keyed by owner AND repo, so two owners' repositories with
the same name never share a checkout, and a stale earlier clone is never analysed. The analysed
commit SHA is recorded so the PR is based on exactly what was measured.
"""

import re
import shlex

from seo_agents.shared.errors.error_reporting import require_success
from seo_agents.shared.workflow_support.step_logger import done, start
from seo_agents.shared.precondition_verifiers.github_verifier import GitHubVerifier, is_commit_sha

CLONE_ROOT = "/tmp/seo-agents"


def owner_repo(github_url):
    clean = github_url.strip().rstrip("/").removesuffix(".git")
    owner, repo = clean.split("/")[-2:]
    return owner, repo


def repo_folder(github_url):
    owner, repo = owner_repo(github_url)
    safe = re.sub(r"[^A-Za-z0-9._-]", "_", owner + "__" + repo)
    return CLONE_ROOT + "/" + (safe or "repo")


def clone_command(github_url, target):
    q_target = shlex.quote(target)
    return ("rm -rf -- " + q_target + " && mkdir -p -- " + shlex.quote(target.rsplit("/", 1)[0] or "/")
            + " && git clone --depth 1 -- " + shlex.quote(github_url) + " " + q_target)


def head_sha(runner, target):
    result = runner.run("git -C " + shlex.quote(target) + " rev-parse HEAD")
    sha = (result.stdout or "").strip() if result.success else ""
    return sha if is_commit_sha(sha) else None


def clone_repo(runner, github_url, target_dir=None):
    """Fresh clone; returns the checkout path. Use `head_sha(runner, path)` for the analysed commit."""
    GitHubVerifier().verify_repository_url(github_url, "Refusing to clone a non-GitHub or malformed URL")
    target = target_dir or repo_folder(github_url)
    begun = start("clone " + github_url)
    result = runner.run(clone_command(github_url, target))
    require_success(result, "Clone failed:\n", include_output=True)
    done("clone " + github_url, begun)
    return target


class GitRepositoryCloner:
    """Tool: fresh shallow clone of a GitHub repository (keyed by owner/repo) and its analysed commit SHA."""

    def clone(self, runner, github_url, target_dir=None):
        return clone_repo(runner, github_url, target_dir)

    def head_sha(self, runner, target):
        return head_sha(runner, target)

    def folder(self, github_url):
        return repo_folder(github_url)
