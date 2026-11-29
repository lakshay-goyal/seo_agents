"""CannibalizationResolver: when two pages accepted keywords with the same search intent, keep it on the stronger page.

    accepted records of every page
      -> candidate pairs across pages (same keyword | token Jaccard >= overlap_threshold | top-10 SERP overlap)
      -> judge.same_intent(pairs)  (identical keywords skip the judge: same intent by definition)
      -> same intent: keep on the page with the best composite_score * content_alignment,
                      demote the other to REJECT + CANNIBALIZATION (reason names the winning page)
"""

from __future__ import annotations

from seo_agents.keyword_research.keyword_domain_models import RejectionCode
from seo_agents.keyword_research.keyword_page_assignment.keyword_record_accessors import (demote_to_rejected,
                                                                                          keyword_strength, slot_of)
from seo_agents.keyword_research.keyword_text_normalization import set_jaccard, normalize, stemmed_content_token_set
from seo_agents.shared.errors.error_reporting import describe_error
from seo_agents.shared.workflow_support.step_logger import log


def serp_urls(record):
    serp = record.evidence.serp if record.evidence is not None else None
    return {r.url for r in (serp.results if serp else []) if r.result_type == 'organic' and r.position <= 10}


class CannibalizationResolver:
    """Finds same-intent keyword pairs across pages and demotes the weaker keyword of each pair."""

    def __init__(self, judge, *, same_intent_threshold, overlap_threshold, serp_overlap, max_pairs):
        """judge: anything with same_intent(pairs, evidence) (None = only identical keywords are merged)."""
        self.judge = judge
        self.same_intent_threshold = same_intent_threshold
        self.overlap_threshold = overlap_threshold
        self.serp_overlap = serp_overlap
        self.max_pairs = max_pairs

    def candidate_pairs(self, accepted):
        """[(similarity, left, right)] across different pages, identical keywords first."""
        # (normalized keyword, content tokens, top-10 SERP URLs) of every record, computed once for all the pairs
        features = [(normalize(r.candidate.keyword), stemmed_content_token_set(r.candidate.keyword), serp_urls(r))
                    for r in accepted]
        pairs = []
        for i, left in enumerate(accepted):
            left_keyword, left_tokens, left_serp = features[i]
            for j in range(i + 1, len(accepted)):
                right = accepted[j]
                if left.candidate.page_id == right.candidate.page_id:
                    continue
                right_keyword, right_tokens, right_serp = features[j]
                if left_keyword == right_keyword:
                    pairs.append((2.0, left, right))
                    continue
                similarity = set_jaccard(left_tokens, right_tokens)
                shared_serp = len(left_serp & right_serp)
                if similarity >= self.overlap_threshold or (shared_serp and shared_serp >= self.serp_overlap):
                    pairs.append((max(similarity, shared_serp / 10), left, right))
        pairs.sort(key=lambda p: -p[0])
        return pairs

    def same_intent_scores(self, pairs, records):
        asked = [(l.candidate.keyword, r.candidate.keyword) for s, l, r in pairs if s < 2.0][:self.max_pairs]
        if not asked or self.judge is None:
            return {}
        evidence = {}
        for record in records:
            if record.evidence is not None:
                evidence.setdefault(record.candidate.keyword, record.evidence)
        try:
            return dict(self.judge.same_intent(asked, evidence) or {})
        except Exception as error:  # noqa: BLE001 - mapping must still produce a plan
            log(f'keyword mapping: same_intent failed ({describe_error(error)}); only identical keywords merged')
            return {}

    def resolve_cannibalization(self, pages, records, corpora):
        accepted = [r for r in records if slot_of(r)]
        pairs = self.candidate_pairs(accepted)
        scores = self.same_intent_scores(pairs, records)
        out = []
        for similarity, left, right in pairs:
            if not slot_of(left) or not slot_of(right):
                continue  # already demoted by a stronger pair
            key, rkey = (left.candidate.keyword, right.candidate.keyword), (right.candidate.keyword, left.candidate.keyword)
            probability = 1.0 if similarity >= 2.0 else scores.get(key, scores.get(rkey))
            if probability is None or probability < self.same_intent_threshold:
                continue
            ls, rs = keyword_strength(left, corpora), keyword_strength(right, corpora)
            winner, loser = (left, right) if ls >= rs else (right, left)
            win_page = pages[winner.candidate.page_id]
            reason = (f"cannibalization: '{loser.candidate.keyword}' has the same search intent as '{winner.candidate.keyword}' "
                      f"(p={probability:.2f}), which is kept on {win_page.url} (score x alignment "
                      f"{max(ls, rs):.1f} vs {min(ls, rs):.1f})")
            demote_to_rejected(loser, RejectionCode.CANNIBALIZATION, reason, mapped_page_id=winner.candidate.page_id)
            out.append({'keyword': loser.candidate.keyword, 'page_id': loser.candidate.page_id,
                        'winner_keyword': winner.candidate.keyword, 'winner_page_id': winner.candidate.page_id,
                        'same_intent': round(probability, 3), 'reason': reason})
        if out:
            log(f'keyword mapping: {len(out)} cannibalizing keywords moved to their stronger page')
        return out
