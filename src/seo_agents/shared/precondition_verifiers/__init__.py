"""Verification layer: precondition checks pulled out of the code that does the work.

Files, in reading order:
    github_verifier.py       GitHubVerifier: repository URL, commit SHA, branch name, login, push branch
    environment_verifier.py  EnvironmentVerifier: required variables (GITHUB_TOKEN, OPENROUTER_API_KEY), provider
                             credentials, positive-int settings, Docker --env-file entries
    input_verifier.py        InputVerifier: container entrypoint arguments, analysis bundle, seo_reports folder
                             (site model present), repository-relative paths

A verifier either returns quietly (or returns the verified value) or raises an error from seo_agents/shared/errors/
(InvalidInputError, ConfigurationError, PreconditionError). The CLI boundary decides how that error is shown.
Domain rules (report contracts, SEO checks, LLM answer validation) stay in their feature packages.

Like shared/config/ and shared/workflow_support/, this package never imports a feature package or
external_service_clients.
"""

from seo_agents.shared.precondition_verifiers.environment_verifier import EnvironmentVerifier
from seo_agents.shared.precondition_verifiers.github_verifier import GitHubVerifier, is_commit_sha, is_valid_github_url
from seo_agents.shared.precondition_verifiers.input_verifier import InputVerifier

__all__ = ["EnvironmentVerifier", "GitHubVerifier", "InputVerifier", "is_commit_sha", "is_valid_github_url"]
