"""Route constants: resolve `path: P.ABOUT`, `ROUTES.blog` or `${BASE}/x` to a literal path from this module or its imports."""

from __future__ import annotations

import re

from seo_agents.codebase_exploration.source_code_analysis.source_parsing.element_index.module_and_template_resolution import resolve_module
from seo_agents.codebase_exploration.source_code_analysis.route_discovery.framework_route_adapters.source_bracket_matching import index_after_matching_bracket, blank_nested_bracket_contents


STRING_CONST = re.compile(r'''(?:export\s+)?(?:const|let|var)\s+(\w+)\s*(?::\s*[\w<>\[\]|]+\s*)?=\s*(['"`])([^'"`$]*)\2''')
OBJECT_CONST = re.compile(r'''(?:export\s+)?(?:const|let|var)\s+(\w+)\s*(?::\s*[\w<>\[\]|.]+\s*)?=\s*(?=\{)|export\s+default\s+(?=\{)''')
ENUM_CONST = re.compile(r'''(?:export\s+)?(?:const\s+)?enum\s+(\w+)\s*(?=\{)''')


def _object_strings(body, prefix, out, depth=0):
    """{KEY: '/x', NESTED: {A: '/y'}} -> out['P.KEY'], out['P.NESTED.A'] (one level of nesting is plenty)."""
    flat = blank_nested_bracket_contents(body)
    for match in re.finditer(r'''(?:^|[{,\s])['"]?(\w+)['"]?\s*[:=]\s*(['"`])([^'"`$]*)\2''', flat):
        out[prefix + '.' + match.group(1)] = match.group(3)
    if depth < 2:
        for match in re.finditer(r'''(?:^|[{,\s])['"]?(\w+)['"]?\s*:\s*(?=\{)''', flat):
            start = match.end()
            _object_strings(body[start:index_after_matching_bracket(body, start)], prefix + '.' + match.group(1), out, depth + 1)


def module_constants(path, files, aliases, depth=0, _seen=None):
    """String constants visible in a module: same-file and (one hop of) imported const/object/enum literals."""
    seen = _seen if _seen is not None else set()
    if path in seen or path not in files or depth > 2:
        return {}
    seen.add(path)
    source = files[path]
    out = {m.group(1): m.group(3) for m in STRING_CONST.finditer(source)}
    for match in OBJECT_CONST.finditer(source):
        start = match.end()
        _object_strings(source[start:index_after_matching_bracket(source, start)], match.group(1) or 'default', out)
    for match in ENUM_CONST.finditer(source):
        start = match.end()
        _object_strings(source[start:index_after_matching_bracket(source, start)], match.group(1), out)
    for match in re.finditer(r'''import\s+(?:(\w+)\s*,?\s*)?(?:\{([^}]+)\}|\*\s+as\s+(\w+))?\s*from\s+['"]([^'"]+)['"]''', source):
        default, named, namespace, spec = match.groups()
        target = resolve_module(path, spec, files, aliases)
        if not target or target == path:
            continue
        theirs = module_constants(target, files, aliases, depth + 1, seen)
        if default:
            for key, value in theirs.items():
                if key.startswith('default.'):
                    out[default + key[len('default'):]] = value
        if namespace:
            for key, value in theirs.items():
                out[namespace + '.' + key] = value
        for part in (named or '').split(','):
            part = part.strip()
            if not part:
                continue
            original, _, local = part.partition(' as ')
            original, local = original.strip(), (local or original).strip()
            for key, value in theirs.items():
                if key == original or key.startswith(original + '.'):
                    out[local + key[len(original):]] = value
    return out


def resolve_route_expression(expression, constants):
    """'P.ABOUT' / ABOUT / `${P.BLOG}/:slug` / P.BLOG + '/:slug' -> '/about' etc.; None when unresolvable."""
    expression = expression.strip().strip('{}').strip()
    if len(expression) >= 2 and expression[0] == expression[-1] and expression[0] in '"\'' :
        return expression[1:-1]
    if expression.startswith('`') and expression.endswith('`'):
        missing = []

        def sub(match):
            value = constants.get(match.group(1).strip())
            if value is None:
                missing.append(match.group(1))
            return value or ''
        value = re.sub(r'\$\{([^}]+)\}', sub, expression[1:-1])
        return None if missing else value
    parts = [p.strip() for p in expression.split('+')]
    values = []
    for part in parts:
        if len(part) >= 2 and part[0] == part[-1] and part[0] in '"\'`':
            values.append(part[1:-1])
        elif part in constants:
            values.append(constants[part])
        else:
            return None
    return ''.join(values)
