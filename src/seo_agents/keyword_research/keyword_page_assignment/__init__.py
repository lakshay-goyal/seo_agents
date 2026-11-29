"""Site-wide keyword -> page assignment (cannibalization guard, one primary per page, page plans, topic clusters).

KeywordToPageAssigner composes the collaborators below; each one does one step of the mapping.
Files in reading order:
    keyword_to_page_assigner.py    KeywordToPageAssigner: per-page verdicts -> MappingResult (the site-wide keyword map)
    cannibalization_resolver.py    CannibalizationResolver: same-intent keywords on two pages stay on the stronger page
    primary_keyword_selector.py    PrimaryKeywordSelector: one primary per page, no primary shared by two pages
    page_keyword_plan_builder.py   PageKeywordPlanBuilder: one PageKeywordPlan per page (slots, intent, journey, status)
    content_gap_finder.py          ContentGapFinder: relevant competitor keywords the page copy does not cover
    topic_cluster_builder.py       TopicClusterBuilder: pages sharing a primary topic word -> pillar + cluster pages
    keyword_record_accessors.py    slot_of(), final_status(), first_non_empty_judge_answer(), evidence_metric_value(), keyword_strength(),
                                   demote_to_rejected()
"""

from seo_agents.keyword_research.keyword_page_assignment.keyword_to_page_assigner import KeywordToPageAssigner, MappingResult

__all__ = ['KeywordToPageAssigner', 'MappingResult']
