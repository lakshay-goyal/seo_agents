"""Verification layer: precondition checks pulled out of the code that does the work.

    verification/github_verifier.py       GitHubVerifier: repository URL, commit SHA, branch name, login, push branch
    verification/environment_verifier.py  EnvironmentVerifier: required variables (GITHUB_TOKEN, OPENROUTER_API_KEY),
                                          provider credentials, positive-int settings, Docker --env-file entries
    verification/input_verifier.py        InputVerifier: container entrypoint arguments, analysis bundle,
                                          seo_reports folder (site model present), repository-relative paths

A verifier either returns quietly (or returns the verified value) or raises an error from seo_agents/errors/
(InvalidInputError, ConfigurationError, PreconditionError). The CLI boundary decides how that error is shown.
Domain rules (report contracts, SEO checks, LLM answer validation) stay in their feature packages.

Like config/ and runtime/, this package never imports a feature package or infrastructure.
"""

from seo_agents.verification.environment_verifier import EnvironmentVerifier
from seo_agents.verification.github_verifier import GitHubVerifier, is_commit_sha, is_valid_github_url
from seo_agents.verification.input_verifier import InputVerifier

__all__ = ["EnvironmentVerifier", "GitHubVerifier", "InputVerifier", "is_commit_sha", "is_valid_github_url"]
