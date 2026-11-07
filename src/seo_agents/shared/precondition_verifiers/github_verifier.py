"""GitHub checks: accept only plain github.com repository links, full commit SHAs, safe branch names and logins."""

import re

from seo_agents.shared.errors.exceptions import InvalidInputError, PreconditionError

GITHUB_REPO_URL = re.compile(r'^https://github\.com/[A-Za-z0-9-]+/[A-Za-z0-9._-]+?(?:\.git)?/?$')
COMMIT_SHA = re.compile(r"[0-9a-f]{40}")
SAFE_BRANCH = re.compile(r"[A-Za-z0-9._/-]+")
GITHUB_LOGIN = re.compile(r"[A-Za-z0-9-]+")
PROTECTED_BRANCHES = ("main", "master", "HEAD")


def is_valid_github_url(url):
    """True only for https://github.com/<owner>/<repo>[.git][/]; no query, fragment or shell metacharacters."""
    return isinstance(url, str) and GITHUB_REPO_URL.fullmatch(url) is not None


def is_commit_sha(value):
    """True for a full 40-character lowercase hex commit SHA."""
    return COMMIT_SHA.fullmatch(value) is not None


class GitHubVerifier:
    """Checks on GitHub identifiers before they reach a git / gh command line."""

    def is_valid(self, url):
        """True for a plain repository URL (the CLI turns False into exit code 2)."""
        return is_valid_github_url(url)

    def verify_repository_url(self, url, refusal="Not a valid GitHub repository URL"):
        """`url` when it is a plain repository URL; otherwise InvalidInputError('<refusal>: <url!r>')."""
        if not is_valid_github_url(url):
            raise InvalidInputError(refusal + ": " + repr(url))
        return url

    def verify_base_sha(self, sha):
        """No SHA (use the default branch) or a full commit SHA."""
        if sha is not None and not is_commit_sha(sha):
            raise InvalidInputError("base_sha must be a full commit SHA")

    def verify_branch(self, branch):
        """A branch name made of [A-Za-z0-9._/-] without '..' (it is quoted, but must also be a valid ref)."""
        if not SAFE_BRANCH.fullmatch(branch) or ".." in branch:
            raise InvalidInputError("Unsafe branch name: " + repr(branch))

    def verify_login(self, login):
        """The `gh api user` login is interpolated into the push URL, so it must be a plain GitHub login."""
        if not GITHUB_LOGIN.fullmatch(login):
            raise PreconditionError("Unexpected GitHub login: " + repr(login))

    def verify_push_branch(self, branch):
        """Never push straight to the default branch (or a detached HEAD)."""
        if branch in PROTECTED_BRANCHES:
            raise PreconditionError('refusing to push on ' + branch + '; check out the exploration PR branch first')
