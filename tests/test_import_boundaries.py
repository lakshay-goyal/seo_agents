"""Package layering: every module imports, and the dependency rules between top-level packages hold.

Layers (allowed direction ->):
    config, runtime                    no feature package
    infrastructure                     config, runtime (adapters for external services)
    site_reports                       read side of the exploration JSON; no feature package
    repo_analysis                      feature; no other feature package
    keyword_research                   feature; never imports onpage
    onpage                             feature; checks/on_page + checks/technical never import content_studio
    orchestrator, main, sandbox        composition roots; sandbox never imports keyword_research or onpage
"""

import ast
import importlib
from pathlib import Path

import pytest

SRC = Path(__file__).parents[1] / 'src'
PKG = SRC / 'seo_agents'
FEATURES = ('seo_agents.repo_analysis', 'seo_agents.keyword_research', 'seo_agents.onpage', 'seo_agents.site_reports',
            'seo_agents.sandbox', 'seo_agents.orchestrator', 'seo_agents.main')


def module_name(path):
    parts = path.relative_to(SRC).with_suffix('').parts
    return '.'.join(parts[:-1] if parts[-1] == '__init__' else parts)


MODULES = sorted(module_name(p) for p in PKG.rglob('*.py') if '__pycache__' not in p.parts)


def imports_of(module):
    """Absolute seo_agents.* modules imported anywhere in the module (top level and lazy imports in functions)."""
    path = PKG.parent / (module.replace('.', '/') + '.py')
    if not path.exists():
        path = PKG.parent / module.replace('.', '/') / '__init__.py'
    package = module if path.name == '__init__.py' else module.rpartition('.')[0]
    found = set()
    for node in ast.walk(ast.parse(path.read_text())):
        if isinstance(node, ast.Import):
            found.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            if node.level:
                base = package.rsplit('.', node.level - 1)[0] if node.level > 1 else package
                target = f'{base}.{node.module}' if node.module else base
            else:
                target = node.module or ''
            found.add(target)
            found.update(f'{target}.{alias.name}' for alias in node.names)
    return {name for name in found if name == 'seo_agents' or name.startswith('seo_agents.')}


def under(name, prefix):
    return name == prefix or name.startswith(prefix + '.')


# Known, documented exceptions as (module, imported) pairs (docs/architecture/dependency-rules.md).
# Currently none. Adding to this set is a design decision.
ALLOWED = set()


def violations(source_prefix, forbidden):
    return sorted((m, i) for m in MODULES if under(m, source_prefix)
                  for i in imports_of(m) if any(under(i, f) for f in forbidden) and (m, i) not in ALLOWED)


@pytest.mark.parametrize('module', [m for m in MODULES if not m.endswith('.__main__')])
def test_every_module_imports(module):
    importlib.import_module(module)


RULES = [
    ('seo_agents.repo_analysis', ('seo_agents.keyword_research', 'seo_agents.onpage', 'seo_agents.site_reports',
                                  'seo_agents.sandbox')),
    ('seo_agents.keyword_research', ('seo_agents.onpage',)),
    ('seo_agents.sandbox', ('seo_agents.keyword_research', 'seo_agents.onpage')),
    ('seo_agents.site_reports', tuple(f for f in FEATURES if f != 'seo_agents.site_reports')),
    ('seo_agents.infrastructure', FEATURES),
    # adapters for third-party data / Jev import no feature package at all
    ('seo_agents.infrastructure.seo_providers', FEATURES),
    ('seo_agents.infrastructure.typesafe', FEATURES),
    # the model layer may use config + runtime only
    ('seo_agents.infrastructure.llm', FEATURES),
    ('seo_agents.config', FEATURES + ('seo_agents.infrastructure',)),
    ('seo_agents.runtime', FEATURES + ('seo_agents.infrastructure',)),
    ('seo_agents.onpage.checks.on_page', ('seo_agents.onpage.content_studio',)),
    ('seo_agents.onpage.checks.technical', ('seo_agents.onpage.content_studio',)),
]


@pytest.mark.parametrize('source, forbidden', RULES, ids=[r[0] for r in RULES])
def test_import_boundaries(source, forbidden):
    assert any(under(m, source) for m in MODULES), f'no modules under {source}'
    assert violations(source, forbidden) == []


def test_allowed_exceptions_are_still_real():
    """Drop an ALLOWED entry once the import is gone, so the exception list cannot go stale."""
    for module, imported in ALLOWED:
        assert imported in imports_of(module), (module, imported)


def test_scanner_sees_lazy_imports():
    """Guard against a vacuous pass: a known lazy (function-level) import must be detected."""
    assert 'seo_agents.infrastructure.llm.usage_tracking' in imports_of('seo_agents.repo_analysis.site_model.site_model_builder')
