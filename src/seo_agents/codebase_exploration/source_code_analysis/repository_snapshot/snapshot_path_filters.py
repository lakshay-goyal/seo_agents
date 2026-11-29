"""Which repository paths a snapshot walks: directories it never enters and the text file extensions it reads.

    SKIP_DIRS   dependency, VCS, build-output, virtualenv and cache directories (never captured)
    TEXT_EXTS   source / markup extensions the offline React extractor scans for pages and routes
"""

SKIP_DIRS = {
    "node_modules", ".git", ".next", "dist", "build", ".venv", "venv",
    "__pycache__", ".pytest_cache", ".ruff_cache", "coverage",
}

TEXT_EXTS = {
    ".tsx", ".jsx", ".ts", ".js", ".html", ".htm", ".md", ".mdx",
    ".vue", ".svelte", ".astro",
}
