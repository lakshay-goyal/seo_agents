"""ExpandKeywordCandidatesNode ('expand'): page loop step 2, provider expansions (related keywords + questions) fill
the batch.

Seeds are last iteration's fresh accepts, or the page seeds plus the first generated candidates. toolkit.expand runs
while primary/secondary/short-tail keywords are still needed, toolkit.questions while questions are. The results join
the page's candidate pool and the most relevant pool items fill the batch up to candidates_per_iteration.
"""

from __future__ import annotations

from dataclasses import replace

from seo_agents.keyword_research.keyword_research_nodes.page_candidate_pool import admit, relevance_order
from seo_agents.shared.errors.error_reporting import attempt


class ExpandKeywordCandidatesNode:
    """Page loop: provider expansions (related + questions) join the pool; the most relevant fill the batch."""

    def __init__(self, components, *, expand_limit, question_limit):
        """components: KeywordResearchComponents, gives the (lazily built) toolkit. expand_limit / question_limit: how
        many related keywords / questions one toolkit call returns (SEO_KEYWORD_EXPAND_LIMIT / _QUESTION_LIMIT)."""
        self.components = components
        self.expand_limit = expand_limit
        self.question_limit = question_limit

    def __call__(self, state):
        page, market, needs, iteration = state['page'], state['market'], state['needs'], state['iteration']
        toolkit, seen = self.components.toolkit, set(state.get('seen') or ())
        batch, errors = list(state.get('batch') or []), list(state.get('errors') or [])
        seeds = list(state.get('fresh_accepts') or []) or (state.get('seeds') or []) + [c.keyword for c in batch[:5]]
        found = []
        if seeds and (needs['primary'] or needs['secondary'] or needs['short_tail']):
            found += attempt(lambda: list(toolkit.expand(seeds[:10], market, limit=self.expand_limit) or []),
                             'expand', errors)
        if seeds and needs['question']:
            found += attempt(lambda: list(toolkit.questions(seeds[:5], market, limit=self.question_limit) or []),
                             'questions', errors)
        pool = list(state.get('pool') or []) + admit(found, page.page_id, seen)
        room = max(0, state['targets'].candidates_per_iteration)
        ordered = relevance_order(pool, page, needs)
        taken = [replace(c, iteration=iteration) for c in ordered[:room]]
        return {'batch': batch + taken, 'pool': ordered[room:], 'seen': seen, 'errors': errors}
