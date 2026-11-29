"""Package layering: every module imports, and the dependency rules between top-level packages hold.

Layers, bottom to top (a package may import only from the layers below it):
    utils                               settings (config.py) and credentials (env_config.py); imports nothing from
                                        seo_agents, only the standard library and python-dotenv
    shared/workflow_support             step logger, LangGraph reducers, ordered rule chain, JSON file cache, URL host names, UTC timestamps; imports nothing else
    shared/errors                       exception types, exit codes, error reporting; imports workflow_support only
    shared/precondition_verifiers       GitHub / environment / input checks; imports errors (+ workflow_support)
    shared/observability                the agent run log (events, AgentRunLogger, sinks); imports workflow_support + errors only
    shared/exploration_contract         the exploration data contract both sides of seo_reports/ import (page field record,
                                        exploration signals); imports nothing else from seo_agents
    shared/config                       models, prompts, signal profiles, tool registry; no stage package
    external_service_clients            OpenRouter LLM, keyword data APIs, TypeSafe Jev, Langfuse tracing; shared/ only
    agent_observability                 starts / ends the logging of one run, instruments tool calls; shared/ + clients,
                                        never a stage (it reaches the tool classes only through the registry, by name)
    exploration_report_reader           read side of seo_reports/ for steps 4-5; no stage package, no clients
    codebase_exploration    (step 3)    no other stage; source_code_analysis is its bottom layer; collectors and
                                        live_site_measurement never reach up into site_model or report writers
    keyword_research        (step 4)    never imports seo_optimization, codebase_exploration or the sandbox
    off_page_seo            (step 6)    reads seo_reports/ through exploration_report_reader; never imports another stage
                                        except the content studio's keyless DuckDuckGoWebSearch (one documented exception)
    seo_optimization        (step 5)    never imports codebase_exploration or the sandbox; on-page / technical
                                        checks never import new_article_generation; its building blocks
                                        (llm_content_writer, content_validation, change_proposals,
                                        json_ld_structured_data) never import the check framework or outputs
    docker_sandbox, report_publishing   sandbox + publishing; never import keyword_research, seo_optimization or off_page_seo
    agent_evaluation        (step 8)    evaluators + LLM judge; reads the run log and seo_reports/ only: never imports a
                                        stage, the sandbox, publishing or the pipeline (and no stage imports it)
    seo_pipeline, main                  composition roots; main (host side) only starts the docker sandbox
"""

import ast
import importlib
from pathlib import Path
import sys

import pytest

SRC = Path(__file__).parents[1] / 'src'
PKG = SRC / 'seo_agents'
FEATURES = ('seo_agents.codebase_exploration', 'seo_agents.keyword_research', 'seo_agents.seo_optimization',
            'seo_agents.off_page_seo',
            'seo_agents.exploration_report_reader', 'seo_agents.docker_sandbox', 'seo_agents.report_publishing',
            'seo_agents.seo_pipeline', 'seo_agents.main', 'seo_agents.agent_observability', 'seo_agents.agent_evaluation')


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
# Adding to this set is a design decision.
ALLOWED = {
    # off-page reuses the content studio's keyless web search instead of duplicating it (lazy import in the factory)
    ('seo_agents.off_page_seo.off_page_component_factory',
     'seo_agents.seo_optimization.new_article_generation.duckduckgo_web_search'),
    ('seo_agents.off_page_seo.off_page_component_factory',
     'seo_agents.seo_optimization.new_article_generation.duckduckgo_web_search.DuckDuckGoWebSearch'),
}


def violations(source_prefix, forbidden):
    return sorted((m, i) for m in MODULES if under(m, source_prefix)
                  for i in imports_of(m) if any(under(i, f) for f in forbidden) and (m, i) not in ALLOWED)


@pytest.mark.parametrize('module', [m for m in MODULES if not m.endswith('.__main__')])
def test_every_module_imports(module):
    importlib.import_module(module)


CE = 'seo_agents.codebase_exploration'
SO = 'seo_agents.seo_optimization'
OP = 'seo_agents.off_page_seo'
EVAL = 'seo_agents.agent_evaluation'
OBSERVABILITY = 'seo_agents.agent_observability'
STAGES = (CE, 'seo_agents.keyword_research', SO, OP)

RULES = [
    # ---- top-level layers
    ('seo_agents.main', ('seo_agents.codebase_exploration', 'seo_agents.keyword_research', 'seo_agents.seo_optimization',
                         'seo_agents.exploration_report_reader', 'seo_agents.seo_pipeline', 'seo_agents.report_publishing',
                         EVAL)),
    (CE, ('seo_agents.keyword_research', SO, OP, 'seo_agents.exploration_report_reader', 'seo_agents.docker_sandbox',
          'seo_agents.report_publishing', 'seo_agents.seo_pipeline', EVAL)),
    ('seo_agents.keyword_research', (SO, CE, OP, 'seo_agents.docker_sandbox', 'seo_agents.report_publishing',
                                     'seo_agents.seo_pipeline', EVAL)),
    (SO, (CE, OP, 'seo_agents.docker_sandbox', 'seo_agents.report_publishing', 'seo_agents.seo_pipeline', EVAL)),
    (OP, (CE, SO, 'seo_agents.keyword_research', 'seo_agents.docker_sandbox', 'seo_agents.report_publishing',
          'seo_agents.seo_pipeline', EVAL)),
    ('seo_agents.docker_sandbox', ('seo_agents.keyword_research', SO, OP, 'seo_agents.exploration_report_reader', EVAL)),
    ('seo_agents.report_publishing', ('seo_agents.keyword_research', SO, OP, 'seo_agents.exploration_report_reader',
                                      'seo_agents.seo_pipeline', EVAL)),
    # ---- observability and evaluation: both sit beside the stages and never reach into them
    (OBSERVABILITY, STAGES + ('seo_agents.exploration_report_reader', 'seo_agents.docker_sandbox',
                              'seo_agents.report_publishing', 'seo_agents.seo_pipeline', 'seo_agents.main', EVAL)),
    (EVAL, STAGES + ('seo_agents.docker_sandbox', 'seo_agents.report_publishing', 'seo_agents.seo_pipeline',
                     'seo_agents.main')),
    ('seo_agents.shared.observability', FEATURES + ('seo_agents.external_service_clients', 'seo_agents.shared.config',
                                                    'seo_agents.shared.precondition_verifiers')),
    ('seo_agents.exploration_report_reader', tuple(f for f in FEATURES if f != 'seo_agents.exploration_report_reader')
     + ('seo_agents.external_service_clients',)),
    ('seo_agents.external_service_clients', FEATURES),
    ('seo_agents.shared.config', FEATURES + ('seo_agents.external_service_clients',)),
    ('seo_agents.shared.workflow_support', FEATURES + ('seo_agents.external_service_clients', 'seo_agents.shared.config',
                                                       'seo_agents.shared.errors', 'seo_agents.shared.precondition_verifiers',
                                                       'seo_agents.shared.observability')),
    ('seo_agents.shared.errors', FEATURES + ('seo_agents.external_service_clients', 'seo_agents.shared.config',
                                             'seo_agents.shared.precondition_verifiers', 'seo_agents.shared.observability')),
    ('seo_agents.shared.precondition_verifiers', FEATURES + ('seo_agents.external_service_clients', 'seo_agents.shared.config')),
    ('seo_agents.shared.exploration_contract', FEATURES + ('seo_agents.external_service_clients', 'seo_agents.shared.config',
                                                           'seo_agents.shared.errors', 'seo_agents.shared.precondition_verifiers',
                                                           'seo_agents.shared.observability', 'seo_agents.shared.workflow_support')),
    # ---- seo_optimization: checks never use the article generator; building blocks sit below checks and outputs
    (f'{SO}.on_page_seo_checks', (f'{SO}.new_article_generation',)),
    (f'{SO}.technical_seo_checks', (f'{SO}.new_article_generation',)),
    (f'{SO}.llm_content_writer', (f'{SO}.new_article_generation', f'{SO}.seo_check_framework')),
    (f'{SO}.content_validation', (f'{SO}.seo_check_framework', f'{SO}.new_article_generation', f'{SO}.llm_content_writer',
                                  f'{SO}.optimization_report_output')),
    (f'{SO}.change_proposals', (f'{SO}.seo_check_framework', f'{SO}.new_article_generation', f'{SO}.optimization_report_output')),
    (f'{SO}.json_ld_structured_data', (f'{SO}.seo_check_framework', f'{SO}.new_article_generation',
                                       f'{SO}.optimization_report_output')),
    # ---- codebase_exploration: source_code_analysis is the bottom layer; collectors and measurement never reach up
    (f'{CE}.source_code_analysis', (f'{CE}.seo_signal_collectors', f'{CE}.deprecated_llm_category_extractors',
                                    f'{CE}.site_model', f'{CE}.live_site_measurement', f'{CE}.exploration_report_writers')),
    (f'{CE}.seo_signal_collectors', (f'{CE}.site_model', f'{CE}.exploration_report_writers', f'{CE}.live_site_measurement',
                                     f'{CE}.deprecated_llm_category_extractors')),
    (f'{CE}.live_site_measurement', (f'{CE}.seo_signal_collectors', f'{CE}.site_model', f'{CE}.exploration_report_writers',
                                     f'{CE}.deprecated_llm_category_extractors')),
    (f'{CE}.exploration_report_writers', (f'{CE}.seo_signal_collectors',)),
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
    assert 'seo_agents.external_service_clients.openrouter_llm.token_usage_tracking' in imports_of(
        'seo_agents.codebase_exploration.site_model.site_model_assembly.site_facts_and_planning_index')


UTILS = 'seo_agents.utils'


def test_utils_is_a_bottom_layer():
    """utils/ (settings and credentials) is read by every layer, so it imports nothing from seo_agents, and nothing
    outside the standard library except python-dotenv."""
    modules = [m for m in MODULES if under(m, UTILS)]
    assert modules
    assert [(m, i) for m in modules for i in imports_of(m) if not under(i, UTILS)] == []
    for module in modules:
        path = PKG.parent / (module.replace('.', '/') + '.py')
        if not path.exists():
            path = PKG.parent / module.replace('.', '/') / '__init__.py'
        tree = ast.parse(path.read_text())
        imported = {alias.name.split('.')[0] for node in ast.walk(tree) if isinstance(node, ast.Import) for alias in node.names}
        imported |= {node.module.split('.')[0] for node in ast.walk(tree)
                     if isinstance(node, ast.ImportFrom) and node.module and not node.level}
        assert {name for name in imported if name not in sys.stdlib_module_names} <= {'dotenv', 'seo_agents'}, module


def test_site_model_workflow_does_not_import_its_entry_point():
    """explore_site (site_model_builder) starts SiteModelWorkflow; the workflow must not import back (no cycle)."""
    assert 'seo_agents.codebase_exploration.site_model.site_model_builder' not in imports_of(
        'seo_agents.codebase_exploration.site_model.site_model_workflow')
