"""Safety for model-supplied regular expressions: safe_compile() refuses risky patterns, timed_search() bounds a search.

Part of the DEPRECATED opt-in path (deprecated_llm_category_extractors/, SEO_RUN_LLM_AGENTS=1).
"""

import re

MAX_PATTERN = 300
GREP_SECONDS = 5.0
NESTED_QUANTIFIER = re.compile(r'\((?:[^()\\]|\\.)*[+*}](?:[^()\\]|\\.)*\)\s*[+*{]')
try:  # the `regex` module supports per-call timeouts; stdlib `re` cannot be interrupted
    import regex as _regex  # type: ignore
except ImportError:  # pragma: no cover - depends on the environment
    _regex = None


def safe_compile(pattern, literal=False):
    """Compile a model-supplied pattern defensively. Returns (compiled, error)."""
    if not pattern:
        return None, 'Pattern must not be empty'
    if len(pattern) > MAX_PATTERN:
        return None, f'Pattern longer than {MAX_PATTERN} characters'
    if literal:
        return re.compile(re.escape(pattern), re.I), None
    if NESTED_QUANTIFIER.search(pattern) or re.search(r'\\[1-9]', pattern):
        return None, 'Nested quantifiers / backreferences are not allowed (catastrophic backtracking risk); simplify the regex'
    try:
        if _regex is not None:
            return _regex.compile(pattern, _regex.I | _regex.V0), None
        return re.compile(pattern, re.I), None
    except Exception as error:  # noqa: BLE001 - re.error / regex.error
        return None, 'Invalid regex: ' + str(error)[:200]


def timed_search(compiled, line):
    if _regex is not None and isinstance(compiled, _regex.Pattern):
        return compiled.search(line, timeout=0.2)
    return compiled.search(line)
