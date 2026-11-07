"""LlmGapResolver: the one object the site model uses to resolve attribution gaps with a small LLM (stage F).

Each attribution gap becomes a self-contained task packet (target <= ~6k tokens) that needs no tools. The model
answers with a constrained JSON object (candidate IDs and enums, never coordinates or edit kinds); code validates
it and derives kind/file/line/col from the chosen candidate.

    gap_task_builder.py             gaps -> task packets
    gap_task_prompts.py             task -> SKILL.md prompt (shared/config/prompts/gap_workers)
    gap_task_solver.py              model calls: validation ladder, votes, backoff, auth fail-fast, result cache
    provider_auth_failure_latch.py  the run-wide auth fail-fast switch (ProviderAuthFailureLatch)
    gap_answer_validation.py        JSON response schemas + validators
    gap_result_applier.py           resolved answer -> page model edit (GAP_RESULT_APPLIERS_BY_TASK_KIND)
    route_adapter_learner.py        URL rules for unrecognised frameworks (route-adapter task)

Model tiers per task: shared/config/llm_model_settings.py (AGENT_MODELS['gap_worker.<skill>']).
"""

from seo_agents.shared.config.llm_model_settings import agent_model
from seo_agents.shared.config.agent_tool_registry import tools_for
from seo_agents.codebase_exploration.llm_gap_resolution import gap_result_applier
from seo_agents.codebase_exploration.llm_gap_resolution import gap_task_builder
from seo_agents.codebase_exploration.llm_gap_resolution import gap_task_solver
from seo_agents.codebase_exploration.llm_gap_resolution import route_adapter_learner
from seo_agents.codebase_exploration.llm_gap_resolution.gap_task_prompts import TASK_SKILL


class LlmGapResolver:
    """LLM agent (small tier first): build gap tasks, solve each one with a validated model answer, apply it.

    Stateless: SiteModelStageFactory (site_model/site_model_stages/) shares one instance across its stages."""

    @staticmethod
    def model_settings(task):
        """shared/config/llm_model_settings.py settings for a task type such as 'attribute_value'."""
        return agent_model('gap_worker.' + TASK_SKILL[task])

    @staticmethod
    def tools(task):
        return tools_for('gap_worker.' + TASK_SKILL[task])

    def build_tasks(self, gaps, pages, ctx, fingerprint):
        return gap_task_builder.build_tasks(gaps, pages, ctx, fingerprint)

    def solve(self, task, family=None, *, model_factory=None):
        return gap_task_solver.solve(task, family, model_factory=model_factory)

    def apply(self, task, result, page, ctx):
        return gap_result_applier.apply_gap_answer_to_page(task, result, page, ctx)

    def learn_route_adapter(self, snapshot, fingerprint, *, model_factory=None):
        return route_adapter_learner.learn_adapter(snapshot, fingerprint, model_factory=model_factory)

    def apply_learned_rules(self, files, rules):
        return route_adapter_learner.apply_learned_rules(files, rules)
