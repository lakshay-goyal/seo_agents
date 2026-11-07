"""PageKeywordPlanBuilder: one PageKeywordPlan per page from the settled records (the keyword_map.json entries).

Per page: the slots (accepted keywords, strongest first), the intent and journey stage (from the primary's Jev
judgments, then the provider intent, then a vote of the page's keywords), competitor URLs, content gaps
(ContentGapFinder), loop iterations and complete/partial/failed status. Then TopicClusterBuilder sets the clusters.
"""

from __future__ import annotations

from collections import Counter

from seo_agents.keyword_research.keyword_domain_models import Intent, PageKeywordPlan
from seo_agents.keyword_research.keyword_page_assignment.content_gap_finder import ContentGapFinder
from seo_agents.keyword_research.keyword_page_assignment.keyword_record_accessors import (INTENT_KEYS, JOURNEY_KEYS,
                                                                                          SLOTS, as_intent, first_non_empty_judge_answer,
                                                                                          keyword_strength,
                                                                                          evidence_metric_value,
                                                                                          slot_of)
from seo_agents.keyword_research.keyword_page_assignment.topic_cluster_builder import TopicClusterBuilder

INTENT_JOURNEY = {Intent.INFORMATIONAL: 'awareness', Intent.COMMERCIAL: 'consideration', Intent.TRANSACTIONAL: 'decision',
                  Intent.LOCAL: 'decision', Intent.NAVIGATIONAL: 'retention'}
JOURNEY_STAGES = {'awareness', 'consideration', 'decision', 'retention'}


class PageKeywordPlanBuilder:
    """{page_id: PageKeywordPlan} from the mapper's settled records."""

    def __init__(self, content_gap_finder=None, topic_cluster_builder=None):
        self.content_gap_finder = content_gap_finder or ContentGapFinder()
        self.topic_cluster_builder = topic_cluster_builder or TopicClusterBuilder()

    def build_plans(self, pages, results, records, corpora, business, targets):
        by_page = {pid: [] for pid in pages}
        for record in records:
            by_page.setdefault(record.candidate.page_id, []).append(record)
        plans = {}
        for page_id, page in pages.items():
            rows = by_page.get(page_id) or []
            ranked = sorted([r for r in rows if slot_of(r)], key=lambda r: -keyword_strength(r, corpora))
            slots = {name: [r.candidate.keyword for r in ranked if slot_of(r) == name] for name in SLOTS}
            primary = next((r for r in ranked if slot_of(r) == 'primary'), None)
            intent, journey = self.intent_and_journey(primary, ranked)
            result = results.get(page_id) or {}
            plans[page_id] = PageKeywordPlan(
                page_id=page_id, url=page.url, intent=intent, journey_stage=journey,
                primary=primary.candidate.keyword if primary else None, secondary=slots['secondary'],
                questions=slots['question'], conversational=slots['conversational'], short_tail=slots['short_tail'],
                competitor_urls=list(result.get('competitor_urls') or []),
                content_gaps=self.content_gap_finder.content_gaps(rows, corpora.get(page_id, set())),
                iterations=int(result.get('iterations') or 0),
                status=self.plan_completeness_status(result, slots, targets))
        self.topic_cluster_builder.assign_clusters(pages, plans, records, business)
        return plans

    @staticmethod
    def intent_and_journey(primary, ranked):
        intent = None
        if primary is not None:
            intent = as_intent(first_non_empty_judge_answer(primary.verdict, INTENT_KEYS)) \
                or as_intent(evidence_metric_value(primary, 'provider_intent')) or primary.candidate.hypothesized_intent
        if intent is None and ranked:
            votes = Counter(i for i in (as_intent(first_non_empty_judge_answer(r.verdict, INTENT_KEYS)) or r.candidate.hypothesized_intent
                                        for r in ranked) if i)
            intent = votes.most_common(1)[0][0] if votes else None
        journey = first_non_empty_judge_answer(primary.verdict, JOURNEY_KEYS) if primary is not None else None
        journey = str(journey).lower() if journey and str(journey).lower() in JOURNEY_STAGES else INTENT_JOURNEY.get(intent)
        return intent, journey

    @staticmethod
    def plan_completeness_status(result, slots, targets):
        """failed | complete | partial: complete when every slot meets its target (only a primary without targets)."""
        if result.get('status') == 'failed':
            return 'failed'
        if targets is None:
            return 'complete' if slots['primary'] else 'partial'
        need = {'primary': targets.primary, 'secondary': targets.secondary, 'question': targets.question,
                'conversational': targets.conversational, 'short_tail': targets.short_tail}
        return 'complete' if all(len(slots[k]) >= n for k, n in need.items()) else 'partial'
