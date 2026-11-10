"""TrajectoryQualityJudge: did the agent take a sensible, efficient path through the run?

The deterministic trajectory evaluators check facts (every step finished, no tool loop over the limit, cost under the
budget). This judge reads the run the way a senior engineer reads a trace and answers the question code cannot:
"was this a GOOD way to do the job?" - repeated or redundant work, errors that were swallowed instead of handled,
model calls that bought nothing, steps in an order that made later steps work with less.

Evidence (rubric 'trajectory-quality'):
    run_facts    the totals of the run (llm_judge/run_facts_collector.py)
    timeline     the condensed run log (llm_judge/run_timeline_formatter.py)

Skipped when the run log holds no agent activity.
"""

import json

from seo_agents.agent_evaluation.evaluation_domain_models import EvaluationCategory
from seo_agents.agent_evaluation.llm_judge.graded_run_activity import GradedRunActivity
from seo_agents.agent_evaluation.llm_judge.run_facts_collector import RunFactsCollector
from seo_agents.agent_evaluation.llm_judge.run_timeline_formatter import RunTimelineFormatter
from seo_agents.agent_evaluation.llm_judge_evaluators.base_llm_judge_evaluator import BaseLlmJudgeEvaluator

SMALLEST_TIMELINE_CHARS = 2000
PACKET_OVERHEAD_CHARS = 600      # room for the packet's own keys and notices around the evidence


class TrajectoryQualityJudge(BaseLlmJudgeEvaluator):
    name = 'trajectory_quality_judge'
    rubric_name = 'trajectory-quality'
    category = EvaluationCategory.TRAJECTORY
    stage = 'pipeline'
    description = 'Did the agent take a sensible, efficient path (no redundant work, errors handled, sound ordering)?'

    def evidence_missing_reason(self, run):
        return None if GradedRunActivity(run).has_activity() else 'the run log has no agent activity to grade'

    def collect_evidence(self, run):
        facts = RunFactsCollector().collect(run)
        used = len(json.dumps(facts, ensure_ascii=False, default=str)) + PACKET_OVERHEAD_CHARS
        timeline_chars = max(SMALLEST_TIMELINE_CHARS, self.settings.judge_evidence_chars - used)
        return {'run_facts': facts, 'timeline': RunTimelineFormatter(timeline_chars).format(run)}

    def evidence_item_count(self, evidence):
        """The number of timeline lines the judge read."""
        return len(evidence['timeline'].splitlines())
