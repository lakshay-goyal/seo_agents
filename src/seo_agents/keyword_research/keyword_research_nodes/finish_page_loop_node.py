"""FinishPageLoopNode ('finish'): page loop exit, record why the loop stopped and keep every never-judged candidate.

Pool items that never reached a batch become `unevaluated` records, so keyword_research.csv holds every candidate.
The conditional edge that leads here (judge -> generate | finish) is should_continue() in keyword_research_state.py.
"""

from __future__ import annotations

from seo_agents.keyword_research.keyword_domain_models import KeywordRecord
from seo_agents.keyword_research.keyword_research_state import stop_reason


class FinishPageLoopNode:
    """Page loop: record why the loop stopped; pool items never judged become `unevaluated` rows."""

    name = 'finish'

    def __call__(self, state):
        records = list(state.get('records') or [])
        for candidate in state.get('pool') or []:
            records.append(KeywordRecord(candidate=candidate, evidence=None, verdict=None, final_status='unevaluated'))
        return {'records': records, 'pool': [], 'stop_reason': stop_reason(state) or 'max_iterations'}
