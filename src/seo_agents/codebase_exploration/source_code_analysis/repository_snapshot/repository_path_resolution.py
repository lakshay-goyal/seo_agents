"""Repository path helpers: the absolute checkout root, and a file path written relative to it.

    resolve_repo_path(repo_path)        absolute repository root (the current directory when none is given)
    path_relative_to_repo(repo, path)   `path` relative to `repo`, or unchanged when it lies outside the repository
"""

from pathlib import Path


def resolve_repo_path(repo_path=None):
    """Absolute path of the repository (`repo_path`, else the current working directory)."""
    if repo_path:
        return Path(repo_path).resolve()
    return Path.cwd().resolve()


def path_relative_to_repo(repo, path):
    """`path` as a string relative to `repo`; the full path string when it is not inside `repo`."""
    try:
        return str(path.relative_to(repo))
    except ValueError:
        return str(path)
