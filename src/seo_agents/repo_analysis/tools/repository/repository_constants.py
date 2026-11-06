"""Repository snapshot skip-dirs, text extensions and legacy report file names, plus path helpers."""

from pathlib import Path


SKIP_DIRS = {
    "node_modules", ".git", ".next", "dist", "build", ".venv", "venv",
    "__pycache__", ".pytest_cache", ".ruff_cache", "coverage",
}

TEXT_EXTS = {
    ".tsx", ".jsx", ".ts", ".js", ".html", ".htm", ".md", ".mdx",
    ".vue", ".svelte", ".astro",
}

REPORT_FILES = {
    "content": "content.json",
    "page_structure": "page_structure.json",
    "internal_links": "internal_links.json",
    "metadata": "metadata.json",
    "media": "media.json",
    "urls": "urls.json",
    "eeat": "eeat.json",
}


def resolve_repo_path(repo_path=None):
    if repo_path:
        return Path(repo_path).resolve()
    return Path.cwd().resolve()


def rel(repo, path):
    try:
        return str(path.relative_to(repo))
    except ValueError:
        return str(path)
