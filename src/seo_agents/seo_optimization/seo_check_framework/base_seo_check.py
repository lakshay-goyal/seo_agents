"""Base class for every SEO check of the optimization stage (run once per selected page, pages in parallel)."""

from __future__ import annotations

from seo_agents.shared.config.llm_model_settings import agent_model
from seo_agents.shared.config.agent_tool_registry import tools_for


class BaseSeoCheck:
    """One SEO checklist item (on-page, technical or quality assurance).

    name          LangGraph node name and the key of this check's result per page (an output contract: never rename)
    skill         shared/config/prompts/onpage/<skill>/SKILL.md (the prompt for model checks, the documentation otherwise)
    seo_category  'on_page' | 'technical' | 'quality_assurance' (SeoCheckFactory groups the checks by it)
    uses_model    True when the check calls the content writer (model settings: llm_model_settings 'onpage.<skill>')
    depends_on    checks that must have finished ('done') for the page, else this check is skipped for it
    """

    name = ''
    skill = ''
    seo_category = ''
    uses_model = False
    depends_on = ()

    @property
    def model_settings(self):
        return agent_model('onpage.' + self.skill) if self.uses_model else None

    @property
    def tools(self):
        return tools_for('onpage.' + self.name)

    def run(self, ctx, prior, writer):
        """ctx: page context (exploration JSON only); prior: earlier check results for the page; writer: ContentWriter."""
        raise NotImplementedError

    def __repr__(self):
        return type(self).__name__ + '(' + repr(self.name) + ')'
