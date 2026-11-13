"""Keep settings, verification and error handling in their layers (utils/, shared/precondition_verifiers/,
shared/errors/).

    1. An `if <environment read>: raise ...` check belongs in shared/precondition_verifiers/ (EnvironmentVerifier).
    2. '<ExceptionType>: <message>' text is built by shared.errors describe_error / labelled_error, nowhere else.
    3. A broad `except Exception: pass` around a resource's close() is shared.errors close_quietly.
    4. Settings and credentials are read through utils/ (config.py readers, env_config.py accessors): no other module
       calls os.getenv / os.environ.get / os.environ[...] or looks a setting or credential name up in a mapping,
       except the documented modules below that copy the environment as a whole.
"""

import ast
from pathlib import Path

from seo_agents.utils import config, env_config

PKG = Path(__file__).parents[1] / 'src' / 'seo_agents'
MODULES = sorted(p for p in PKG.rglob('*.py') if '__pycache__' not in p.parts)
# Runs as `python -I -B` in an isolated subprocess and must stay standard-library only, so it cannot use shared/errors/.
STDLIB_ONLY = {'codebase_exploration/deprecated_llm_category_extractors/sandboxed_script/script_worker.py'}


def relative(path):
    return path.relative_to(PKG).as_posix()


# Functions that read a setting or a credential (utils/config.py readers, utils/env_config.py accessors).
UTILS_READERS = {name for name in dir(config) if name.startswith('setting_')} | {
    name for name in dir(env_config) if callable(getattr(env_config, name)) and not name.startswith('_')
    and getattr(getattr(env_config, name), '__module__', '') == env_config.__name__
    and name not in {'load_env_files', 'drop_blank_env'}}
SETTING_AND_CREDENTIAL_NAMES = set(config.SETTING_NAMES) | set(env_config.CREDENTIAL_ENV_NAMES)
# Modules that read the process environment directly, and why (docs/architecture/dependency-rules.md).
DIRECT_ENVIRONMENT_READERS = {
    'main.py': 'forward_env copies every credential and setting override set in the host shell into the container',
}


def is_os_environment_read(node):
    """os.getenv(...), os.environ.get(...) or a read of os.environ[...]."""
    if isinstance(node, ast.Subscript):
        return isinstance(node.ctx, ast.Load) and ast.unparse(node.value) == 'os.environ'
    return isinstance(node, ast.Call) and ast.unparse(node.func) in {'os.getenv', 'os.environ.get'}


def is_env_read(node):
    """A direct environment read, or a setting / credential read through utils/."""
    if is_os_environment_read(node):
        return True
    return isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in UTILS_READERS


def looks_up_a_setting_by_name(node):
    """<mapping>.get('<SETTING OR CREDENTIAL NAME>'), e.g. env.get('SEO_RUN_ID'), outside utils/."""
    return isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr == 'get' \
        and bool(node.args) and isinstance(node.args[0], ast.Constant) and node.args[0].value in SETTING_AND_CREDENTIAL_NAMES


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


def test_settings_and_credentials_are_read_through_utils():
    found = [place for place in offenders(is_os_environment_read, 'utils/')
             if place.split(':')[0] not in DIRECT_ENVIRONMENT_READERS]
    assert found == []
    assert offenders(looks_up_a_setting_by_name, 'utils/') == []


def test_direct_environment_readers_are_still_real():
    """Drop an entry once its module no longer reads the environment, so the exception list cannot go stale."""
    for name in DIRECT_ENVIRONMENT_READERS:
        assert any(is_os_environment_read(node) for node in ast.walk(ast.parse((PKG / name).read_text()))), name


def test_every_setting_name_read_through_utils_is_configured():
    """A literal name passed to a utils reader must exist in utils/config.py (settings) or utils/env_config.py
    (credentials); a typo would otherwise only fail when that line runs."""
    unknown = []
    for path in MODULES:
        for node in ast.walk(ast.parse(path.read_text())):
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in UTILS_READERS \
                    and node.args and isinstance(node.args[0], ast.Constant) and isinstance(node.args[0].value, str):
                expected = env_config.CREDENTIAL_ENV_NAMES if node.func.id == 'credential_value' else config.SETTING_NAMES
                if node.args[0].value not in expected:
                    unknown.append(relative(path) + ':' + str(node.lineno) + ' ' + node.args[0].value)
    assert unknown == []


def test_rules_detect_violations():
    """Guard against a vacuous pass: each rule flags a known-bad snippet."""
    bad = ast.parse("if not os.getenv('X'):\n    raise RuntimeError('x')\n"
                    "if not setting_text('SEO_SITE_URL'):\n    raise RuntimeError('x')\n"
                    "v = os.environ['SEO_MAX_PAGES']\n"
                    "w = env.get('SEO_RUN_ID')\n"
                    "m = type(e).__name__ + ': ' + str(e)\n"
                    "n = f'{type(e).__name__}: {e}'\n"
                    "try:\n    c.close()\nexcept Exception:\n    pass\n")
    nodes = list(ast.walk(bad))
    assert sum(env_check_that_raises(n) for n in nodes) == 2
    assert sum(is_os_environment_read(n) for n in nodes) == 2
    assert sum(looks_up_a_setting_by_name(n) for n in nodes) == 1
    assert sum(formats_type_and_message(n) for n in nodes) == 2
    assert any(swallowed_close(n) for n in nodes)
