"""Commit seo_reports/onpage/ in the checkout that holds it and push the current branch (updates the open PR)."""

from __future__ import annotations

from pathlib import Path
import subprocess

from seo_agents.verification.github_verifier import GitHubVerifier

COMMIT_MESSAGE = 'chore(seo-agents): add on-page SEO proposals (current vs expected)'


def git(repo, *args):
    return subprocess.run(['git', '-C', str(repo), *args], check=True, capture_output=True, text=True).stdout.strip()


def publish(out_dir, message=COMMIT_MESSAGE):
    out = Path(out_dir).resolve()
    repo = Path(git(out, 'rev-parse', '--show-toplevel'))
    branch = git(repo, 'rev-parse', '--abbrev-ref', 'HEAD')
    GitHubVerifier().verify_push_branch(branch)
    relative = out.relative_to(repo).as_posix()
    git(repo, 'add', '--', relative)
    if not git(repo, 'status', '--porcelain', '--', relative):
        return 'nothing to commit'
    git(repo, 'commit', '-q', '-m', message)
    git(repo, 'push', 'origin', branch)
    return git(repo, 'rev-parse', 'HEAD') + ' on ' + branch


class OnpagePrPublisher:
    """Tool: commit seo_reports/onpage/ and push the current (exploration PR) branch."""

    def publish(self, out_dir, message=COMMIT_MESSAGE):
        return publish(out_dir, message)
