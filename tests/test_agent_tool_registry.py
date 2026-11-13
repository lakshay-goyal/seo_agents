"""shared/config/agent_tool_registry.py and shared/config/llm_model_settings.py must describe the code exactly (no stale or missing entries)."""

import inspect
import unittest

from seo_agents.shared.config.llm_model_settings import AGENT_MODELS
from seo_agents.keyword_research.keyword_research_state import PAGE_LOOP_NODES, WORKFLOW_NODES
from seo_agents.keyword_research.keyword_research_workflow import KeywordResearchWorkflow
from seo_agents.off_page_seo.off_page_seo_state import WORKFLOW_NODES as OFF_PAGE_WORKFLOW_NODES
from seo_agents.off_page_seo.off_page_seo_workflow import OffPageSeoWorkflow
from seo_agents.shared.config.prompts import (GAP_WORKER_PROMPTS_DIR, KEYWORD_RESEARCH_PROMPTS_DIR, OFFPAGE_PROMPTS_DIR,
                                             ONPAGE_PROMPTS_DIR)
from seo_agents.shared.config.agent_tool_registry import (AGENT_TOOLS, LEGACY_EXTRACTOR_DRAFT_TOOLS, LEGACY_EXTRACTOR_HANDOFF_TOOLS,
                                         LEGACY_EXTRACTOR_TOOLS, TOOL_CLASSES, tool_class)
from seo_agents.seo_optimization.seo_check_framework.seo_check_factory import SeoCheckFactory
from seo_agents.codebase_exploration.llm_gap_resolution.gap_task_prompts import TASK_SKILL
from seo_agents.codebase_exploration.deprecated_llm_category_extractors.langchain_repository_tools.repository_toolset import RepositoryToolset
from seo_agents.codebase_exploration.seo_signal_collectors.seo_signal_collector_factory import SeoSignalCollectorFactory
from seo_agents.codebase_exploration.site_model.site_model_workflow import SiteModelWorkflow


class ToolMappingTests(unittest.TestCase):
    def test_every_tool_resolves_to_a_class(self):
        for name in TOOL_CLASSES:
            self.assertTrue(inspect.isclass(tool_class(name)), name)

    def test_every_mapped_tool_is_registered(self):
        for agent, tools in AGENT_TOOLS.items():
            for tool in tools:
                self.assertIn(tool, TOOL_CLASSES, agent + ' -> ' + tool)

    def test_every_agent_check_and_stage_has_a_mapping(self):
        for collector in SeoSignalCollectorFactory().create_all_in_run_order():
            self.assertIn(collector.name, AGENT_TOOLS, collector)
        for check in SeoCheckFactory().create_all_in_run_order():
            self.assertIn('onpage.' + check.name, AGENT_TOOLS, check)
        site_model_nodes = [n for n in SiteModelWorkflow({}).build_graph().get_graph().nodes if not n.startswith('__')]
        self.assertEqual(len(site_model_nodes), 8)
        for node in site_model_nodes:
            self.assertIn('site_model.' + node, AGENT_TOOLS, node)
        for skill in TASK_SKILL.values():
            self.assertIn('gap_worker.' + skill, AGENT_TOOLS, skill)

    def test_every_keyword_research_node_has_a_mapping(self):
        workflow = KeywordResearchWorkflow(toolkit=object(), generator=object(), judge=object())
        outer = [n for n in workflow.build_graph().get_graph().nodes if not n.startswith('__')]
        loop = [n for n in workflow.build_page_loop().get_graph().nodes if not n.startswith('__')]
        self.assertEqual(outer, list(WORKFLOW_NODES))
        self.assertEqual(sorted(loop), sorted(PAGE_LOOP_NODES))
        for node in outer:
            self.assertIn('keyword_research.' + node, AGENT_TOOLS, node)
        for node in loop:
            self.assertIn('keyword_research.page_loop.' + node, AGENT_TOOLS, node)

    def test_every_off_page_node_has_a_mapping(self):
        workflow = OffPageSeoWorkflow(component_factory=object())
        nodes = [n for n in workflow.build_graph().get_graph().nodes if not n.startswith('__')]
        self.assertEqual(nodes, list(OFF_PAGE_WORKFLOW_NODES))
        for node in nodes:
            self.assertIn('offpage.' + node, AGENT_TOOLS, node)

    def test_collectors_only_read_results_of_earlier_collectors(self):
        seen = set()
        for collector in SeoSignalCollectorFactory().create_all_in_run_order():
            self.assertLessEqual(set(collector.requires), seen, collector)
            seen.add(collector.name)

    def test_legacy_extractor_tools_match_mapping(self):
        snapshot = {'files': {'a.html': '<h1>x</h1>'}, 'assets': {}, 'sha256': 's'}
        full = [t.name for t in RepositoryToolset(snapshot, set(), draft={'extractor.py': ''}, handoff={'urls': {}}).as_langchain_tools()]
        self.assertEqual(full, list(LEGACY_EXTRACTOR_TOOLS))
        plain = [t.name for t in RepositoryToolset(snapshot, set()).as_langchain_tools()]
        self.assertEqual(plain, [n for n in LEGACY_EXTRACTOR_TOOLS
                                 if n not in LEGACY_EXTRACTOR_DRAFT_TOOLS + LEGACY_EXTRACTOR_HANDOFF_TOOLS])


class ModelSettingsTests(unittest.TestCase):
    def test_every_model_entry_has_a_prompt(self):
        for key in AGENT_MODELS:
            stage, _, skill = key.partition('.')
            if stage == 'gap_worker':
                self.assertTrue((GAP_WORKER_PROMPTS_DIR / skill / 'SKILL.md').exists(), key)
            elif stage == 'onpage':
                self.assertTrue((ONPAGE_PROMPTS_DIR / skill / 'SKILL.md').exists(), key)
            elif stage == 'keyword_research':
                self.assertTrue((KEYWORD_RESEARCH_PROMPTS_DIR / skill / 'SKILL.md').exists(), key)
            elif stage == 'offpage':
                self.assertTrue((OFFPAGE_PROMPTS_DIR / skill / 'SKILL.md').exists(), key)

    def test_model_checks_and_gap_tasks_have_model_settings(self):
        for check in SeoCheckFactory().create_all_in_run_order():
            self.assertEqual(('onpage.' + check.skill) in AGENT_MODELS, check.uses_model, check)
        for skill in TASK_SKILL.values():
            self.assertIn('gap_worker.' + skill, AGENT_MODELS)

    def test_prompt_frontmatter_holds_no_model_settings(self):
        for directory in (GAP_WORKER_PROMPTS_DIR, ONPAGE_PROMPTS_DIR, KEYWORD_RESEARCH_PROMPTS_DIR):
            for path in directory.glob('*/SKILL.md'):
                front = path.read_text().split('---')[1]
                for key in ('tier:', 'ladder:', 'votes:', 'temperature:'):
                    self.assertNotIn('\n' + key, front, path)


if __name__ == '__main__':
    unittest.main()
