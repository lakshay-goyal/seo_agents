"""ContentGapFinder: competitor-ranked keywords judged relevant that the page copy does not cover yet."""

from __future__ import annotations

from seo_agents.keyword_research.keyword_domain_models import Decision, RejectionCode, Source
from seo_agents.keyword_research.keyword_page_assignment.keyword_record_accessors import evidence_metric_value, slot_of
from seo_agents.keyword_research.keyword_text_normalization import coverage


class ContentGapFinder:
    """PageKeywordPlan.content_gaps: relevant competitor keywords with page coverage < 0.6, highest volume first."""

    @staticmethod
    def content_gaps(rows, corpus, limit=15):
        """Competitor-ranked keywords judged relevant (accepted, or valid but over quota) the page copy does not cover."""
        gaps = []
        for record in rows:
            if record.candidate.source != Source.COMPETITOR_REVERSE or record.verdict is None:
                continue
            codes = set(record.verdict.rejection_codes)
            relevant = slot_of(record) or (record.verdict.decision == Decision.REJECT and codes == {RejectionCode.QUOTA_FULL})
            covered = coverage(record.candidate.keyword, corpus)
            if relevant and covered is not None and covered < 0.6:
                gaps.append(record)
        gaps.sort(key=lambda r: -(evidence_metric_value(r, 'search_volume') or 0))
        out = []
        for record in gaps:
            if record.candidate.keyword not in out:
                out.append(record.candidate.keyword)
        return out[:limit]
