"""SourceModuleLoader: resolve a relative / `@/` import to a repository file and load each SourceModule once.

Part of the DEPRECATED opt-in path (offline mode='static' of deprecated_llm_category_extractors/).
"""

from pathlib import Path

from seo_agents.codebase_exploration.deprecated_llm_category_extractors.offline_react_extractor.react_source_evaluator.source_module import SourceModule


class SourceModuleLoader:
    """Import resolution and the per-engine SourceModule cache (a None entry marks a module still loading)."""

    def __init__(self, engine):
        self.engine = engine
        self.modules = {}

    def resolve(self, path, name):
        """The file a relative or `@/` import of `name` from `path` points to, or None (packages, missing files)."""
        repo = self.engine.repo
        if name.startswith('.'):
            base = path.parent / name
        elif name.startswith('@/'):
            base = (repo / 'src' if (repo / 'src').is_dir() else repo) / name[2:]
        else:
            return None
        candidates = [base] + [Path(str(base) + ext) for ext in ('.tsx', '.jsx', '.ts', '.js', '.json')] + [base / ('index' + ext) for ext in ('.tsx', '.jsx', '.ts', '.js')]
        return next((p.resolve() for p in candidates if p.is_file() and p.resolve().is_relative_to(repo)), None)

    def load(self, path):
        """The cached SourceModule of `path`; None while that module is still loading (import cycle)."""
        path = path.resolve()
        if path in self.modules:
            return self.modules[path]
        self.modules[path] = None
        module = SourceModule(self.engine, path)
        self.modules[path] = module
        return module
