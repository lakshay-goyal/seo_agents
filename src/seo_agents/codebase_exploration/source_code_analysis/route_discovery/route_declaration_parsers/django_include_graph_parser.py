"""django_route_spans_by_file(): Django `path()` / `re_path()` spans per urls.py, with include() prefixes applied.

The include() graph links a child urls module to every (parent file, prefix) that includes it; a child's routes get
every prefix chain (at most 7 levels deep).
"""

import re

DJANGO_PATH = re.compile(r'''\b(?:re_)?path\s*\(\s*r?(['"])([^'"]*)\1\s*,\s*(include\s*\(\s*(?:\(\s*)?(['"])([\w.]+)\4)?''')


def django_route_spans_by_file(index, files):
    """{file: [(start, end, route, is_include)]} with include() prefixes applied."""
    declared = {}
    module_file = {}
    for path in files:
        module_file[path[:-3].replace('/', '.')] = path
    includes = {}  # child file -> [(parent file, prefix)]
    for path in files:
        rows = []
        for match in DJANGO_PATH.finditer(index.files[path]):
            rows.append((match.start(), match.end(), match.group(2), match.group(5)))
            if match.group(5):
                child = next((f for module, f in module_file.items() if module == match.group(5) or module.endswith('.' + match.group(5))), None)
                if child:
                    includes.setdefault(child, []).append((path, match.group(2)))
        declared[path] = rows
    prefixes = {}

    def prefixes_of(path, depth=0):
        if path in prefixes:
            return prefixes[path]
        if path not in includes or depth > 6:
            result = ['']
        else:
            result = [parent_prefix + prefix for parent, prefix in includes[path] for parent_prefix in prefixes_of(parent, depth + 1)]
        prefixes[path] = result
        return result

    output = {}
    for path, rows in declared.items():
        out = []
        for start, end, value, include in rows:
            for prefix in prefixes_of(path):
                route = '/' + (prefix + value).lstrip('^').lstrip('/')
                out.append((start, end, route, bool(include)))
        output[path] = out
    return output
