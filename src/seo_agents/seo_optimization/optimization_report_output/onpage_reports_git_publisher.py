"""Commit seo_reports/onpage/ in the checkout that holds it and push the current branch (updates the open PR)."""

from __future__ import annotations

from pathlib import Path
import subprocess

from seo_agents.shared.precondition_verifiers.github_verifier import GitHubVerifier

COMMIT_MESSAGE = 'chore(seo-agents): add on-page SEO proposals (current vs expected)'


def run_git_command(repo, *args):
    return subprocess.run(['git', '-C', str(repo), *args], check=True, capture_output=True, text=True).stdout.strip()


def commit_and_push_onpage_reports(out_dir, message=COMMIT_MESSAGE):
    """git add/commit the on-page report folder and push the current branch; returns '<sha> on <branch>'."""
    out = Path(out_dir).resolve()
    repo = Path(run_git_command(out, 'rev-parse', '--show-toplevel'))
    branch = run_git_command(repo, 'rev-parse', '--abbrev-ref', 'HEAD')
    GitHubVerifier().verify_push_branch(branch)
    relative = out.relative_to(repo).as_posix()
    run_git_command(repo, 'add', '--', relative)
    if not run_git_command(repo, 'status', '--porcelain', '--', relative):
        return 'nothing to commit'
    run_git_command(repo, 'commit', '-q', '-m', message)
    run_git_command(repo, 'push', 'origin', branch)
    return run_git_command(repo, 'rev-parse', 'HEAD') + ' on ' + branch


class OnpageReportsGitPublisher:
    """Tool: commit seo_reports/onpage/ and push the current (exploration PR) branch."""

    def publish(self, out_dir, message=COMMIT_MESSAGE):
        return commit_and_push_onpage_reports(out_dir, message)
