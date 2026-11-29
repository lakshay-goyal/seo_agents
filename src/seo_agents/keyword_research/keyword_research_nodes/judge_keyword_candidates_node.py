"""JudgeKeywordCandidatesNode ('judge'): page loop step 4, one verdict per batch candidate, recorded as a KeywordRecord.

Every candidate is recorded, accepted or not. A candidate the judge returned no verdict for (or every candidate,
when the judge raised) gets missing_verdict(): REVIEW + judge_error, never a silent rejection. After judging, the
page's accepted records are registered in SiteAcceptedKeywords so the other pages' generators see them.
"""

from __future__ import annotations

from seo_agents.keyword_research.keyword_domain_models import Decision, JudgeVerdict, KeywordRecord, RejectionCode
from seo_agents.keyword_research.keyword_page_assignment.keyword_record_accessors import final_status, slot_of
from seo_agents.keyword_research.keyword_text_normalization import normalize
from seo_agents.shared.errors.error_reporting import describe_error
from seo_agents.shared.workflow_support.step_logger import log


def missing_verdict(candidate, why):
    return JudgeVerdict(keyword=candidate.keyword, page_id=candidate.page_id, decision=Decision.REVIEW, composite_score=None,
                        factor_scores={}, judgments={}, rejection_codes=[RejectionCode.JUDGE_ERROR],
                        reasons=['judge error: ' + why + ' (not a rejection; a human decides)'])


class JudgeKeywordCandidatesNode:
    """Page loop: verdict per candidate -> KeywordRecord (every candidate is recorded, accepted or not)."""

    def __init__(self, components, site_accepted_keywords):
        """components: KeywordResearchComponents, gives the (lazily built) judge; site_accepted_keywords: where this
        page's accepts are shared."""
        self.components = components
        self.site_accepted_keywords = site_accepted_keywords

    def __call__(self, state):
        page, batch, targets = state['page'], list(state.get('batch') or []), state['targets']
        records, evidence, errors = list(state.get('records') or []), state.get('evidence') or {}, list(state.get('errors') or [])
        if not batch:
            return {'fresh_accepts': []}
        why = 'no verdict returned for this keyword'
        try:
            verdicts = self.components.judge.judge(page, state['business'], batch,
                                                 {c.keyword: evidence[c.keyword] for c in batch if c.keyword in evidence},
                                                 accepted=[r for r in records if slot_of(r)], targets=targets) or []
        except Exception as error:  # noqa: BLE001 - a judge failure is REVIEW, never a silent "no"
            log(f'keyword {page.page_id} judge #{state["iteration"]}: {describe_error(error)}')
            why = describe_error(error, 200)
            errors.append('judge: ' + why)
            verdicts = []
        by_keyword = {normalize(v.keyword): v for v in verdicts}
        fresh = []
        for candidate in batch:
            record = KeywordRecord(candidate=candidate, evidence=evidence.get(candidate.keyword),
                                   verdict=by_keyword.get(candidate.keyword) or missing_verdict(candidate, why))
            record.final_status = final_status(record)
            records.append(record)
            if slot_of(record):
                fresh.append(candidate.keyword)
        self.site_accepted_keywords.register_accepted(page.page_id, [r for r in records if slot_of(r)])
        counts = {}
        for record in records[-len(batch):]:
            counts[record.verdict.decision.value] = counts.get(record.verdict.decision.value, 0) + 1
        log(f'keyword {page.page_id} iteration {state["iteration"]}: {len(batch)} judged ('
            + ', '.join(f'{k}={v}' for k, v in sorted(counts.items())) + ')')
        return {'records': records, 'fresh_accepts': fresh, 'errors': errors}
