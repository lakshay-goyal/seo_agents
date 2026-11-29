"""The two LangGraph state types of keyword research, the node names of both graphs, and the loop stop rule.

    KeywordResearchState   outer (site-level) graph state: load -> ... -> write
    PageLoopState          per-page loop subgraph state: generate -> expand -> enrich -> judge -> (generate | finish)
    needs_for / stop_reason  how many accepted keywords a page still needs per slot, and why its loop stops
    should_continue          the page loop's conditional edge after 'judge': 'generate' again or 'finish'
"""

from __future__ import annotations

from typing import Annotated, Any, TypedDict

from seo_agents.keyword_research.keyword_page_assignment.keyword_record_accessors import slot_of
from seo_agents.shared.workflow_support.langgraph_state_reducers import merge_dicts

WORKFLOW_NODES = ('load', 'business_profile', 'competitor_discovery', 'research_loop', 'map', 'write')
PAGE_LOOP_NODES = ('generate', 'expand', 'enrich', 'judge', 'finish')
SLOT_TARGETS = ('primary', 'secondary', 'question', 'conversational', 'short_tail')


def needs_for(targets, records):
    """Accepted keywords still needed per slot ('primary' | 'secondary' | 'question' | 'conversational' | 'short_tail')."""
    have = {name: 0 for name in SLOT_TARGETS}
    for record in records:
        slot = slot_of(record)
        if slot:
            have[slot] += 1
    return {name: max(0, getattr(targets, name) - have[name]) for name in SLOT_TARGETS}


# ---------------------------------------------------------------- state
class KeywordResearchState(TypedDict, total=False):
    reports_dir: str
    out_dir: str
    site_url: str
    only_pages: list
    cli_competitors: list
    market: Any
    targets: Any
    pages: dict                 # page_id -> PageBrief
    origin: str
    own_domain: str
    site_packet: dict
    business: Any
    providers: list
    warnings: list
    jev_mode: str
    competitors: Annotated[dict, merge_dicts]    # page_id -> {'urls', 'keywords', 'errors'}
    page_results: Annotated[dict, merge_dicts]   # page_id -> {'records', 'iterations', 'stop_reason', 'status', ...}
    mapping: Any
    costs: dict
    judge_filters: dict
    generated_at: str
    written: dict


class PageLoopState(TypedDict, total=False):
    page: Any
    business: Any
    market: Any
    targets: Any
    seeds: list
    competitor_keywords: list   # reverse + GSC candidates (also seed the pool)
    site_pages: list            # [{'page_id', 'url', 'title'}] of every selected page (generator anti-cannibalization)
    iteration: int
    needs: dict
    batch: list                 # candidates judged in this iteration
    pool: list                  # provider / competitor candidates waiting for a batch slot
    seen: set
    evidence: dict              # keyword -> KeywordEvidence
    records: list               # every KeywordRecord of this page so far
    fresh_accepts: list         # keywords accepted in the last iteration (next expansion seeds)
    errors: list
    stop_reason: str


def stop_reason(state):
    """None while the page loop should continue, else why it stops."""
    targets = state['targets']
    if not any(needs_for(targets, state.get('records') or []).values()):
        return 'quota_met'
    if state.get('iteration', 0) >= targets.max_iterations:
        return 'max_iterations'
    if not state.get('batch'):
        return 'no_new_candidates'
    return None


def should_continue(state):
    return 'finish' if stop_reason(state) else 'generate'
