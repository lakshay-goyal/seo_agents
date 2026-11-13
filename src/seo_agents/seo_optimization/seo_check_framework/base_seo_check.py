"""Base class for every SEO check of the optimization stage (run once per selected page, pages in parallel), and the
result every check returns (check_result)."""

from __future__ import annotations

from seo_agents.shared.config.llm_model_settings import agent_model
from seo_agents.shared.config.agent_tool_registry import tools_for


def check_result(status='done', data=None, changes=None, errors=None, meta=None, advice=None, client_inputs=None, site_changes=None):
    """What a check returns for one page: {status, data, changes, advice, client_inputs, site_changes, errors, meta}
    (missing parts become {} / []). status: done | skipped | failed. Only status, meta, errors and data are written
    per check to pages/<id>.json; the change lists reach the reports through the QA check."""
    return {'status': status, 'data': data or {}, 'changes': changes or [], 'advice': advice or [],
            'client_inputs': client_inputs or [], 'site_changes': site_changes or [], 'errors': errors or [], 'meta': meta or {}}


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
        """ctx: the page's facts (a PageContextBuilder dict or a PageContext); prior: earlier check results for the
        page; writer: ContentWriter. Returns check_result(...)."""
        raise NotImplementedError

    def __repr__(self):
        return type(self).__name__ + '(' + repr(self.name) + ')'
