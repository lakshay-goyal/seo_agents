"""LlmGapResolver: everything the site model does with a small LLM, behind one object built with a model provider.

Each attribution gap becomes a self-contained task packet (target <= ~6k tokens) that needs no tools. The model
answers with a constrained JSON object (candidate IDs and enums, never coordinates or edit kinds); code validates
it and derives kind/file/line/col from the chosen candidate.

The gap protocol, in the order the site-model workflow uses it:
    build_tasks()        attribution gaps + page records -> task packets (stored in the graph state as 'tasks')
    work_items()         one self-contained work item per task, numbered by the task's position
    resolve_work_item()  one validated model answer: (position, result); the workflow runs these in parallel
    apply_resolutions()  answers back onto the page records, in task order -> GapResolutionOutcome
    report()             the site.json 'gap_workers' block
For an unrecognised stack, learn_route_adapter() + apply_learned_rules() turn model-written URL rules into routes.

The building blocks:
    gap_task_builder.py             gaps -> task packets
    gap_task_prompts.py             task -> SKILL.md prompt (shared/config/prompts/gap_workers)
    gap_task_solver.py              model calls: validation ladder, votes, backoff, auth fail-fast, result cache
    provider_auth_failure_latch.py  the run-wide auth fail-fast switch (ProviderAuthFailureLatch)
    gap_answer_validation.py        JSON response schemas + validators
    gap_result_applier.py           resolved answer -> page model edit (GAP_RESULT_APPLIERS_BY_TASK_KIND)
    route_adapter_learner.py        URL rules for unrecognised frameworks (route-adapter task)

Model tiers per task: shared/config/llm_model_settings.py (AGENT_MODELS['gap_worker.<skill>']).
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field

from seo_agents.codebase_exploration.llm_gap_resolution.gap_result_applier import apply_gap_answer_to_page
from seo_agents.codebase_exploration.llm_gap_resolution.gap_task_builder import build_tasks
from seo_agents.codebase_exploration.llm_gap_resolution.gap_task_solver import solve
from seo_agents.codebase_exploration.llm_gap_resolution.route_adapter_learner import apply_learned_rules, learn_adapter

UNRESOLVED_TASKS_REPORTED = 50


@dataclass
class GapResolutionOutcome:
    """What applying the answers did: counts per '<task kind>:<status>' (plus 'applied'), and the unresolved tasks."""

    counts: Counter = field(default_factory=Counter)
    unresolved: list = field(default_factory=list)


class LlmGapResolver:
    """Builds gap tasks, resolves each one with a validated small-model answer and applies the answers to the pages.

    model_factory: the model provider, called as factory(tier, temperature, label[, escalation=...]) -> chat model
    (default: the OpenRouter gap-worker models; a given factory also bypasses the on-disk answer cache)."""

    def __init__(self, model_factory=None):
        self.model_factory = model_factory

    def build_tasks(self, gaps, pages, ctx, fingerprint):
        """Task packets for the attribution gaps and page-level questions (topic, E-E-A-T, route instances)."""
        return build_tasks(gaps, pages, ctx, fingerprint)

    @staticmethod
    def work_items(tasks, family):
        """One work item per task: the task, the repository's template family and the task's position."""
        return [{'task': task, 'family': family, 'position': position} for position, task in enumerate(tasks)]

    def resolve_work_item(self, item):
        """(position, result) for one work item; result['status'] is 'resolved', 'unresolved' or 'failed'."""
        return item['position'], solve(item['task'], item['family'], model_factory=self.model_factory)

    @staticmethod
    def apply_resolutions(tasks, resolutions, pages_by_id, ctx):
        """Apply every resolved answer to its page, in task order; returns a GapResolutionOutcome."""
        outcome = GapResolutionOutcome()
        for position, result in sorted(resolutions, key=lambda resolution: resolution[0]):
            task = tasks[position]
            outcome.counts[task['task'] + ':' + result['status']] += 1
            if (result['status'] == 'resolved' and task.get('page_id') in pages_by_id
                    and apply_gap_answer_to_page(task, result, pages_by_id[task['page_id']], ctx)):
                outcome.counts['applied'] += 1
            elif result['status'] != 'resolved':
                outcome.unresolved.append({'task': task['task'], 'page_id': task.get('page_id'), 'field': task.get('field'),
                                           'errors': result['errors'][-2:]})
        return outcome

    @staticmethod
    def report(tasks, resolutions, outcome, *, attribution_gaps, enabled):
        """The site.json 'gap_workers' block: totals, outcome counts, escalations, status and unresolved tasks."""
        return {'total': len(tasks), 'attribution_gaps': attribution_gaps,
                'resolved': sum(result['status'] == 'resolved' for _, result in resolutions),
                'applied': outcome.counts['applied'], 'by_outcome': dict(outcome.counts),
                'escalated_to_mid': sum(result['tier'] == 'mid' for _, result in resolutions),
                'status': 'completed' if tasks else ('not-run' if not enabled else 'no-tasks'),
                'unresolved': outcome.unresolved[:UNRESOLVED_TASKS_REPORTED]}

    def learn_route_adapter(self, snapshot, fingerprint):
        """(URL rules, origin) for a stack no framework route adapter recognises; rules are None when none were learned."""
        return learn_adapter(snapshot, fingerprint, model_factory=self.model_factory)

    @staticmethod
    def apply_learned_rules(files, rules):
        """URL rows from learned rules (see route_adapter_learner.apply_learned_rules)."""
        return apply_learned_rules(files, rules)
