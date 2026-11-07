"""Keep verification and error handling in their layers (shared/precondition_verifiers/, shared/errors/).

    1. An `if <environment read>: raise ...` check belongs in shared/precondition_verifiers/ (EnvironmentVerifier).
    2. '<ExceptionType>: <message>' text is built by shared.errors describe_error / labelled_error, nowhere else.
    3. A broad `except Exception: pass` around a resource's close() is shared.errors close_quietly.
"""

import ast
from pathlib import Path

PKG = Path(__file__).parents[1] / 'src' / 'seo_agents'
MODULES = sorted(p for p in PKG.rglob('*.py') if '__pycache__' not in p.parts)
# Runs as `python -I -B` in an isolated subprocess and must stay standard-library only, so it cannot use shared/errors/.
STDLIB_ONLY = {'codebase_exploration/deprecated_llm_category_extractors/sandboxed_script/script_worker.py'}


def relative(path):
    return path.relative_to(PKG).as_posix()


def is_env_read(node):
    return isinstance(node, (ast.Call, ast.Subscript)) and ast.unparse(node).startswith(
        ('os.getenv(', 'os.environ.get(', 'os.environ['))


def is_type_name(node):
    return isinstance(node, ast.Attribute) and node.attr == '__name__' and isinstance(node.value, ast.Call) \
        and ast.unparse(node.value.func) == 'type'


def formats_type_and_message(node):
    """`type(e).__name__ + ': ' ...` or f'{type(e).__name__}: ...'."""
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add) and is_type_name(node.left):
        right = node.right
        while isinstance(right, ast.BinOp):
            right = right.left
        return isinstance(right, ast.Constant) and str(right.value).startswith(': ')
    if isinstance(node, ast.JoinedStr):
        parts = node.values
        return any(isinstance(a, ast.FormattedValue) and is_type_name(a.value) and isinstance(b, ast.Constant)
                   and str(b.value).startswith(': ') for a, b in zip(parts, parts[1:]))
    return False


def offenders(rule, allowed_prefix):
    found = []
    for path in MODULES:
        if relative(path).startswith(allowed_prefix) or relative(path) in STDLIB_ONLY:
            continue
        for node in ast.walk(ast.parse(path.read_text())):
            if rule(node):
                found.append(relative(path) + ':' + str(node.lineno))
    return found


def env_check_that_raises(node):
    return isinstance(node, ast.If) and any(is_env_read(n) for n in ast.walk(node.test)) \
        and any(isinstance(statement, ast.Raise) for statement in node.body)


def swallowed_close(node):
    if not isinstance(node, ast.Try):
        return False
    closes = all(isinstance(s, ast.Expr) and isinstance(s.value, ast.Call)
                 and ast.unparse(s.value.func).endswith('.close') for s in node.body)
    broad_pass = any((h.type is None or ast.unparse(h.type) in {'Exception', 'BaseException'})
                     and len(h.body) == 1 and isinstance(h.body[0], ast.Pass) for h in node.handlers)
    return closes and broad_pass


def test_environment_checks_live_in_the_verification_layer():
    assert offenders(env_check_that_raises, 'shared/precondition_verifiers/') == []


def test_error_text_is_built_by_the_error_layer():
    assert offenders(formats_type_and_message, 'shared/errors/') == []


def test_best_effort_close_uses_close_quietly():
    assert offenders(swallowed_close, 'shared/errors/') == []


def test_stdlib_only_modules_import_nothing_from_the_package():
    for name in STDLIB_ONLY:
        tree = ast.parse((PKG / name).read_text())
        imported = [n.module or '' for n in ast.walk(tree) if isinstance(n, ast.ImportFrom)]
        imported += [a.name for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names]
        assert not [m for m in imported if m.startswith('seo_agents')], name


def test_rules_detect_violations():
    """Guard against a vacuous pass: each rule flags a known-bad snippet."""
    bad = ast.parse("if not os.getenv('X'):\n    raise RuntimeError('x')\n"
                    "m = type(e).__name__ + ': ' + str(e)\n"
                    "n = f'{type(e).__name__}: {e}'\n"
                    "try:\n    c.close()\nexcept Exception:\n    pass\n")
    nodes = list(ast.walk(bad))
    assert any(env_check_that_raises(n) for n in nodes)
    assert sum(formats_type_and_message(n) for n in nodes) == 2
    assert any(swallowed_close(n) for n in nodes)
