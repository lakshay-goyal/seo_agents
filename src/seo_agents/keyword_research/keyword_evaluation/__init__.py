"""Keyword evaluation: deterministic gates + Jev (TypeSafe) atomic judgments + an explicit decision table in code.

Files, in reading order:
    jev_keyword_judge.py        JevKeywordJudge: gates -> Jev judgments -> decision table -> quota fill (keyword_research_protocols.KeywordJudge)
    hard_rejection_gates.py     metric-only hard filters that run before any Jev call
    jev_question_catalog.py     every Jev question, option, criterion and threshold (audit here)
    accept_reject_decision.py   the decision table: gates + judgments + metrics -> accept / reject / review
    composite_keyword_score.py  the 0-100 composite score (weighted normalized factors)
"""

from seo_agents.external_service_clients.typesafe_jev.jev_decision_model_client import JevError, JevResult
from seo_agents.keyword_research.keyword_evaluation.jev_keyword_judge import HEURISTIC_MODE, JevKeywordJudge

__all__ = ['HEURISTIC_MODE', 'JevError', 'JevKeywordJudge', 'JevResult']
