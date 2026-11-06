"""Package layering: every module imports, and the dependency rules between top-level packages hold.

Layers (allowed direction ->):
    config, runtime                    no feature package
    errors                             runtime only (exception types, exit codes, error-handling helpers)
    verification                       errors, runtime (precondition checks: GitHub, environment, CLI input)
    infrastructure                     config, runtime (adapters for external services)
    site_reports                       read side of the exploration JSON; no feature package, no infrastructure
    repo_analysis                      feature; no other feature package; tools never import agents, evidence,
                                       site_model, measurement or output; agents and measurement never import
                                       site_model or output
    keyword_research                   feature; never imports onpage, repo_analysis or sandbox
    onpage                             feature; never imports repo_analysis or sandbox;
                                       checks/on_page + checks/technical never import content_studio;
                                       writer / validation / changes / structured_data never import checks,
                                       content_studio or output
    orchestrator, main, sandbox        composition roots; sandbox never imports keyword_research or onpage;
                                       main never imports a stage package directly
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
    ('seo_agents.main', ('seo_agents.repo_analysis', 'seo_agents.keyword_research', 'seo_agents.onpage',
                         'seo_agents.site_reports')),
    ('seo_agents.repo_analysis', ('seo_agents.keyword_research', 'seo_agents.onpage', 'seo_agents.site_reports',
                                  'seo_agents.sandbox')),
    ('seo_agents.keyword_research', ('seo_agents.onpage', 'seo_agents.repo_analysis', 'seo_agents.sandbox')),
    ('seo_agents.onpage', ('seo_agents.repo_analysis', 'seo_agents.sandbox')),
    ('seo_agents.sandbox', ('seo_agents.keyword_research', 'seo_agents.onpage')),
    ('seo_agents.site_reports', tuple(f for f in FEATURES if f != 'seo_agents.site_reports')
     + ('seo_agents.infrastructure',)),
    ('seo_agents.infrastructure', FEATURES),
    ('seo_agents.config', FEATURES + ('seo_agents.infrastructure',)),
    ('seo_agents.runtime', FEATURES + ('seo_agents.infrastructure',)),
    ('seo_agents.errors', FEATURES + ('seo_agents.infrastructure', 'seo_agents.config', 'seo_agents.verification')),
    ('seo_agents.verification', FEATURES + ('seo_agents.infrastructure', 'seo_agents.config')),
    ('seo_agents.onpage.checks.on_page', ('seo_agents.onpage.content_studio',)),
    ('seo_agents.onpage.checks.technical', ('seo_agents.onpage.content_studio',)),
    # onpage building blocks sit below the checks, the content studio and the output writers
    ('seo_agents.onpage.writer', ('seo_agents.onpage.content_studio', 'seo_agents.onpage.checks')),
    ('seo_agents.onpage.validation', ('seo_agents.onpage.checks', 'seo_agents.onpage.content_studio',
                                      'seo_agents.onpage.writer', 'seo_agents.onpage.output')),
    ('seo_agents.onpage.changes', ('seo_agents.onpage.checks', 'seo_agents.onpage.content_studio',
                                   'seo_agents.onpage.output')),
    ('seo_agents.onpage.structured_data', ('seo_agents.onpage.checks', 'seo_agents.onpage.content_studio',
                                           'seo_agents.onpage.output')),
    # repo_analysis: tools are the bottom layer; agents and measurement never reach up into the site model or output
    ('seo_agents.repo_analysis.tools', ('seo_agents.repo_analysis.agents', 'seo_agents.repo_analysis.evidence',
                                        'seo_agents.repo_analysis.site_model', 'seo_agents.repo_analysis.measurement',
                                        'seo_agents.repo_analysis.output')),
    ('seo_agents.repo_analysis.agents', ('seo_agents.repo_analysis.site_model', 'seo_agents.repo_analysis.output',
                                         'seo_agents.repo_analysis.measurement')),
    ('seo_agents.repo_analysis.measurement', ('seo_agents.repo_analysis.agents', 'seo_agents.repo_analysis.site_model',
                                              'seo_agents.repo_analysis.output', 'seo_agents.repo_analysis.evidence')),
    ('seo_agents.repo_analysis.output', ('seo_agents.repo_analysis.agents',)),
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
