"""Repository snapshot: capture the source once and describe the project it contains.

    snapshot_path_filters.py     SKIP_DIRS (never walked) and TEXT_EXTS (source / markup extensions)
    repository_path_resolution.py  resolve_repo_path(), path_relative_to_repo(): repository root and relative paths
    repository_snapshot.py       RepositorySnapshotTool: bounded, read-only, secret-free snapshot of the checkout
    source_index.py              SourceIndex: line-addressable view over the snapshot (snippets, pointers)
    framework_detection.py       FrameworkDetector: which stack, router, renderer and build outputs a repo uses
    project_profile.py           ProjectProfileTool: manifests, dependencies, scripts, languages, entry points
    hosting_config_parsing.py    redirect/rewrite rules and response headers from vercel/netlify/... config files
"""
