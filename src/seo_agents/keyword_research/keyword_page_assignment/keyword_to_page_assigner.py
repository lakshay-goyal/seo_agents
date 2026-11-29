"""KeywordToPageAssigner: turn per-page verdicts into the site-wide keyword map the on-page stage reads.

    accepted records of every page
      -> CannibalizationResolver: candidate pairs across pages (same keyword | token Jaccard >= SEO_KEYWORD_OVERLAP |
         top-10 SERP overlap) -> judge.same_intent(pairs) (identical keywords skip the judge: same intent by
         definition) -> same intent: keep on the page with the best composite_score * content_alignment, demote the
         other to REJECT + CANNIBALIZATION (reason names the winning page)
      -> PrimaryKeywordSelector: one primary per page (extra primaries -> secondary or QUOTA_FULL; a page that lost
         its primary promotes its strongest secondary), no primary shared by two pages
      -> PageKeywordPlanBuilder: PageKeywordPlan per page: slots, intent + journey stage, competitor URLs, content
         gaps (ContentGapFinder), topic cluster role (TopicClusterBuilder)

Records are copied, never mutated in place; the returned records are the final CSV rows.
"""

from __future__ import annotations

from dataclasses import dataclass, field, replace

from seo_agents.keyword_research.keyword_domain_models import Decision
from seo_agents.keyword_research.keyword_page_assignment.cannibalization_resolver import CannibalizationResolver
from seo_agents.keyword_research.keyword_page_assignment.keyword_record_accessors import final_status, page_tokens
from seo_agents.keyword_research.keyword_page_assignment.page_keyword_plan_builder import PageKeywordPlanBuilder
from seo_agents.keyword_research.keyword_page_assignment.primary_keyword_selector import PrimaryKeywordSelector
from seo_agents.utils.config import setting_text


@dataclass
class MappingResult:
    plans: dict                      # page_id -> PageKeywordPlan
    records: list                    # every KeywordRecord (copies), final_status / mapped_page_id set
    cannibalization: list = field(default_factory=list)   # [{'keyword','page_id','winner_keyword','winner_page_id',...}]
    filters: dict = field(default_factory=dict)


class KeywordToPageAssigner:
    """Tool: site-wide cannibalization guard + PageKeywordPlan per page (composes the three collaborators above)."""

    def __init__(self, judge=None, *, same_intent_threshold=None, overlap_threshold=None, serp_overlap=None, max_pairs=None,
                 primary_keyword_selector=None, page_keyword_plan_builder=None, cannibalization_resolver=None):
        """The three collaborators are injectable; by default the CannibalizationResolver is built from `judge` and
        the thresholds below (settings SEO_KEYWORD_SAME_INTENT / _OVERLAP / _SERP_OVERLAP / _MAX_INTENT_PAIRS when not given)."""
        self.judge = judge
        self.same_intent_threshold = float(same_intent_threshold if same_intent_threshold is not None
                                           else setting_text('SEO_KEYWORD_SAME_INTENT'))
        self.overlap_threshold = float(overlap_threshold if overlap_threshold is not None
                                       else setting_text('SEO_KEYWORD_OVERLAP'))
        self.serp_overlap = int(serp_overlap if serp_overlap is not None else setting_text('SEO_KEYWORD_SERP_OVERLAP'))
        self.max_pairs = int(max_pairs if max_pairs is not None else setting_text('SEO_KEYWORD_MAX_INTENT_PAIRS'))
        self.cannibalization_resolver = cannibalization_resolver or CannibalizationResolver(
            judge, same_intent_threshold=self.same_intent_threshold, overlap_threshold=self.overlap_threshold,
            serp_overlap=self.serp_overlap, max_pairs=self.max_pairs)
        self.primary_keyword_selector = primary_keyword_selector or PrimaryKeywordSelector()
        self.page_keyword_plan_builder = page_keyword_plan_builder or PageKeywordPlanBuilder()

    def filters(self):
        return {'same_intent_threshold': self.same_intent_threshold, 'token_overlap_threshold': self.overlap_threshold,
                'serp_overlap_urls': self.serp_overlap, 'max_intent_pairs': self.max_pairs}

    def map(self, pages, results, *, business=None, targets=None):
        """pages: {page_id: PageBrief}; results: {page_id: {'records', 'iterations', 'status', 'competitor_urls'}}."""
        records = []
        for page_id in pages:
            for record in (results.get(page_id) or {}).get('records') or []:
                copy = replace(record)
                if copy.final_status != 'unevaluated':
                    copy.mapped_page_id = page_id if copy.verdict is not None and copy.verdict.decision != Decision.REJECT else None
                records.append(copy)
        corpora = {pid: page_tokens(page) for pid, page in pages.items()}
        cannibalized = self.cannibalization_resolver.resolve_cannibalization(pages, records, corpora)
        self.primary_keyword_selector.one_primary_per_page(pages, records, corpora, targets)
        for record in records:
            record.final_status = final_status(record)
        plans = self.page_keyword_plan_builder.build_plans(pages, results, records, corpora, business, targets)
        return MappingResult(plans=plans, records=records, cannibalization=cannibalized, filters=self.filters())
