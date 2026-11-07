"""Resolve a JSX/TS file's relative and `@/` imports to files inside the repository (never evaluates code).

    resolve_import_to_file_path()  one import specifier -> an existing file (tries extensions and index files)
    import_map()                   {imported name: file} for every resolvable `import ... from '...'` of a source
Part of the DEPRECATED opt-in path (offline mode='static' of deprecated_llm_category_extractors/).
"""

from pathlib import Path
import re

IMPORT = re.compile(r"import\s+([^;\n]+?)\s+from\s*['\"]([^'\"]+)['\"]")


def resolve_import_to_file_path(repo, path, name):
    """Absolute file path of a relative or `@/` import inside the repo (tries extensions and index files), or None."""
    if name.startswith('.'):
        base = path.parent / name
    elif name.startswith('@/'):
        base = (repo / 'src' if (repo / 'src').is_dir() else repo) / name[2:]
    else:
        return None
    for candidate in [base] + [Path(str(base) + ext) for ext in ('.tsx', '.jsx', '.ts', '.js', '.json')] + [base / ('index' + ext) for ext in ('.tsx', '.jsx', '.ts', '.js')]:
        if candidate.is_file() and candidate.resolve().is_relative_to(repo):
            return candidate.resolve()
    return None


def import_map(repo, path, text):
    """{imported name: resolved file} for the source's imports that resolve inside the repo."""
    result = {}
    for match in IMPORT.finditer(text):
        target = resolve_import_to_file_path(repo, path, match[2])
        if target:
            names = re.findall(r'\b[A-Za-z_$][\w$]*\b', match[1])
            for name in names:
                if name not in {'as', 'type'}:
                    result[name] = target
    return result
