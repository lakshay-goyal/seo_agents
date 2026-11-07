"""The explicit decision table: gates + Jev judgments + metrics -> accept / reject / review. Jev never decides; this does.

Noul bands (jev_question_catalog.NOUL_NO / NOUL_YES = 0.3 / 0.7): NO (<=0.3), UNSETTLED (0.3-0.7), YES (>=0.7).
Score "lowest" = expectation < SCORE_LOWEST_MAX (0.5).  page-type intents = PAGE_TYPE_INTENTS below.

Rows are evaluated top-down. Stage 1 rows are terminal. In stage 2 ALL matching REJECT rows contribute a code; if none
match, the first matching REVIEW row applies; otherwise the keyword is a pre-quota ACCEPT. Stage 3 fills quotas.

| #   | Condition                                                                 | Decision | Code                    |
|-----|---------------------------------------------------------------------------|----------|-------------------------|
| G1  | any hard gate (gates.py)                                                  | REJECT   | gate code(s), no Jev    |
| E1  | Jev call failed, or an expected answer is missing                         | REVIEW   | JUDGE_ERROR (never "no")|
| H1  | no TYPESAFE_API_KEY (heuristic-no-jev mode)                               | REVIEW   | (+ MISSING_DATA if flagged) |
| R1  | page_satisfies_intent NO                                                  | REJECT   | INTENT_MISMATCH         |
| R2  | SERP present and serp_intent not in page-type intents                     | REJECT   | INTENT_MISMATCH         |
| R3  | no SERP, user_intent not in page-type intents, intent_clear YES           | REJECT   | INTENT_MISMATCH         |
| R4  | business_relevant NO                                                      | REJECT   | NOT_RELEVANT            |
| R5  | competitor_brand YES                                                      | REJECT   | COMPETITOR_BRAND        |
| R6  | resolves_user_purpose NO                                                  | REJECT   | UNSATISFIABLE           |
| R7  | kind=question and question_answerable NO                                  | REJECT   | UNSATISFIABLE           |
| R8  | kind=conversational and ai_answer_citable NO                              | REJECT   | UNSATISFIABLE           |
| R9  | content_alignment lowest AND page_extendable NO                           | REJECT   | POOR_CONTENT_ALIGNMENT  |
|     |   (lowest alignment but page_extendable YES -> not a reject: the on-page stage can add a section) |
| R10 | commercial page, kind primary/secondary, conversion_potential lowest      | REJECT   | LOW_CONVERSION          |
| V1  | any KEY_NOUL (intent_clear, page_satisfies_intent, business_relevant,     | REVIEW   | -                       |
|     |   resolves_user_purpose, competitor_brand) UNSETTLED; or the kind Noul    |          |                         |
|     |   UNSETTLED; or alignment lowest and page_extendable UNSETTLED            |          |                         |
| V2  | intent_clear NO (the user_intent Choice is not reliable)                  | REVIEW   | -                       |
| V3  | no SERP and user_intent not in page-type intents and intent_clear not YES | REVIEW   | -                       |
| V4  | user_intent not in page-type intents but serp_intent is (disagreement)    | REVIEW   | -                       |
| V5  | soft gate MISSING_DATA                                                    | REVIEW   | MISSING_DATA            |
| A1  | otherwise                                                                 | ACCEPT*  | - (composite score)     |
| Q1  | *quota for the role full, or short-tail with targets.short_tail == 0      | REJECT   | QUOTA_FULL              |
| Q2  | *variant of a keyword selected earlier in the same batch                  | REJECT   | DUPLICATE               |

Quota fill (Q): pre-quota ACCEPTs sorted by composite score (desc). Roles: long-tail PRIMARY -> primary slot, overflow
to secondary; SECONDARY -> secondary; QUESTION -> question; CONVERSATIONAL -> conversational. Short-tail candidates
only count when targets.short_tail > 0: a short-tail PRIMARY may take the primary slot, otherwise it fills the
short_tail bucket. Remaining capacity = target - already accepted on the page.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from seo_agents.keyword_research.keyword_domain_models import (BusinessProfile, Decision, JudgeVerdict,
                                                               KeywordCandidate, KeywordEvidence, KeywordKind,
                                                               KeywordRecord, PageBrief, RejectionCode,
                                                               ResearchTargets, Tail)
from seo_agents.keyword_research.keyword_evaluation import jev_question_catalog
from seo_agents.keyword_research.keyword_evaluation.hard_rejection_gates import GateHit, accepted_on_page, keyword_key
from seo_agents.keyword_research.keyword_evaluation.composite_keyword_score import composite_score, factor_scores

ALL_INTENTS = frozenset(jev_question_catalog.INTENT_OPTIONS)
ACCEPTED_INTENTS_BY_PAGE_TYPE = {
    'article': {'informational', 'commercial'},
    'docs': {'informational', 'navigational'},
    'product': {'commercial', 'transactional'},
    'collection': {'commercial', 'transactional', 'informational'},
    'category': {'commercial', 'transactional', 'informational'},
    'pricing': {'commercial', 'transactional'},
    'service': {'commercial', 'transactional', 'local'},
    'landing': {'commercial', 'transactional', 'local'},
    'home': {'navigational', 'commercial', 'transactional', 'local', 'informational'},
    'profile': {'navigational', 'informational'},
    'about': {'navigational', 'informational'},
    'contact': {'navigational', 'local', 'transactional'},
}
COMMERCIAL_PAGE_TYPES = {'product', 'collection', 'category', 'pricing', 'service', 'landing'}
COMMERCIAL_SITE_TYPES = {'business', 'ecommerce', 'saas'}


def page_intents(page: PageBrief) -> frozenset[str]:
    return frozenset(ACCEPTED_INTENTS_BY_PAGE_TYPE.get((page.page_type or 'other').lower(), ALL_INTENTS))


def is_commercial_page(page: PageBrief, business: BusinessProfile) -> bool:
    page_type = (page.page_type or '').lower()
    return page_type in COMMERCIAL_PAGE_TYPES or (page_type == 'home' and business.site_type in COMMERCIAL_SITE_TYPES)


def required_questions(with_serp: bool) -> list[str]:
    return [q for q in jev_question_catalog.QUESTIONS if with_serp or q != 'serp_intent']


def _noul_answer(answers, qid):
    a = answers.get(qid)
    return a.get('noul') if isinstance(a, dict) else None


def _choice(answers, qid):
    a = answers.get(qid)
    return a.get('choice') if isinstance(a, dict) else None


def _raw_answer_score(answers, qid):
    """The judge's raw `score` for question `qid`, or None when it was not answered."""
    a = answers.get(qid)
    return a.get('score') if isinstance(a, dict) else None


def _fmt(qid, p):
    return f'{qid} {p:.2f}'


def _verdict(candidate, decision, *, factors, score, judgments, codes=(), reasons=(), payload_ref=None):
    return JudgeVerdict(keyword=candidate.keyword, page_id=candidate.page_id, decision=decision, composite_score=score,
                        factor_scores=factors, judgments=judgments, rejection_codes=list(codes), reasons=list(reasons),
                        jev_payload_ref=payload_ref)


def gate_verdict(candidate: KeywordCandidate, evidence: KeywordEvidence, hits: list[GateHit]) -> JudgeVerdict:
    """Row G1."""
    hard = [h for h in hits if h.hard]
    factors = factor_scores(evidence, None, tail=candidate.tail)
    return _verdict(candidate, Decision.REJECT, factors=factors, score=None, judgments={'mode': 'gates-only'},
                    codes=[h.code for h in hard], reasons=[f'{h.code.value}: {h.reason}' for h in hard])


@dataclass(frozen=True)
class JevAnswerReading:
    """The judge's answers read once (Noul bands, intents, raw scores) for the stage 2 rows R1-R10 and V1-V4."""

    answers: dict
    band: dict
    allowed: frozenset
    page_type: str
    user_intent: str | None
    serp_intent: str | None
    alignment: float | None
    conversion: float | None
    alignment_lowest: bool
    kind_noul: str | None
    with_serp: bool

    @classmethod
    def read(cls, candidate: KeywordCandidate, page: PageBrief, answers: dict, with_serp: bool) -> 'JevAnswerReading':
        alignment = _raw_answer_score(answers, 'content_alignment')
        return cls(
            answers=answers,
            band={q: jev_question_catalog.noul_band(_noul_answer(answers, q))
                  for q, spec in jev_question_catalog.QUESTIONS.items() if spec[0] == 'noul'},
            allowed=page_intents(page),
            page_type=page.page_type or 'unknown',
            user_intent=_choice(answers, 'user_intent'),
            serp_intent=_choice(answers, 'serp_intent'),
            alignment=alignment,
            conversion=_raw_answer_score(answers, 'conversion_potential'),
            alignment_lowest=alignment is not None and alignment < jev_question_catalog.SCORE_LOWEST_MAX,
            kind_noul=jev_question_catalog.KIND_NOULS.get(candidate.kind.value),
            with_serp=with_serp,
        )


@dataclass(frozen=True)
class RejectRow:
    """One REJECT row of the decision table (R1-R10).

    matches(reading, candidate, page, business) -> bool: the row's condition
    reason(reading, candidate, page, business) -> str: the reason text written next to `code` when the row matches
    """

    row_id: str
    code: RejectionCode
    matches: Callable
    reason: Callable


@dataclass(frozen=True)
class ReviewRow:
    """One REVIEW row of the decision table (V1-V4); matches(reading) -> bool, reason(reading) -> str."""

    row_id: str
    matches: Callable
    reason: Callable


def _noul_no_detail(reading: JevAnswerReading, qid: str) -> str:
    """'<qid> <answer> <= NOUL_NO': the evidence quoted by a row that fires on a NO band."""
    return f'{_fmt(qid, _noul_answer(reading.answers, qid))} <= {jev_question_catalog.NOUL_NO}'


# Every matching row contributes (code, reason), in this order.
REJECT_ROWS = (
    RejectRow('R1', RejectionCode.INTENT_MISMATCH,
              matches=lambda reading, candidate, page, business: reading.band['page_satisfies_intent'] == 'no',
              reason=lambda reading, candidate, page, business: (
                  f'searcher would not be satisfied on this {reading.page_type} page '
                  f'({_noul_no_detail(reading, "page_satisfies_intent")})')),
    RejectRow('R2', RejectionCode.INTENT_MISMATCH,
              matches=lambda reading, candidate, page, business: reading.with_serp and reading.serp_intent not in reading.allowed,
              reason=lambda reading, candidate, page, business: (
                  f'SERP intent "{reading.serp_intent}" does not fit a {reading.page_type} page '
                  f'(fits: {", ".join(sorted(reading.allowed))})')),
    RejectRow('R3', RejectionCode.INTENT_MISMATCH,
              matches=lambda reading, candidate, page, business: (
                  not reading.with_serp and reading.user_intent not in reading.allowed and reading.band['intent_clear'] == 'yes'),
              reason=lambda reading, candidate, page, business: (
                  f'user intent "{reading.user_intent}" does not fit a {reading.page_type} page (no SERP data)')),
    RejectRow('R4', RejectionCode.NOT_RELEVANT,
              matches=lambda reading, candidate, page, business: reading.band['business_relevant'] == 'no',
              reason=lambda reading, candidate, page, business: (
                  f'not something "{business.offering}" provides ({_noul_no_detail(reading, "business_relevant")})')),
    RejectRow('R5', RejectionCode.COMPETITOR_BRAND,
              matches=lambda reading, candidate, page, business: reading.band['competitor_brand'] == 'yes',
              reason=lambda reading, candidate, page, business: (
                  f'names another company\'s brand ({_fmt("competitor_brand", _noul_answer(reading.answers, "competitor_brand"))} '
                  f'>= {jev_question_catalog.NOUL_YES})')),
    RejectRow('R6', RejectionCode.UNSATISFIABLE,
              matches=lambda reading, candidate, page, business: reading.band['resolves_user_purpose'] == 'no',
              reason=lambda reading, candidate, page, business: (
                  f'page has no answer/offer for the need ({_noul_no_detail(reading, "resolves_user_purpose")})')),
    RejectRow('R7/R8', RejectionCode.UNSATISFIABLE,
              matches=lambda reading, candidate, page, business: bool(reading.kind_noul and reading.band[reading.kind_noul] == 'no'),
              reason=lambda reading, candidate, page, business: (
                  f'{candidate.kind.value}: {_noul_no_detail(reading, reading.kind_noul)}')),
    RejectRow('R9', RejectionCode.POOR_CONTENT_ALIGNMENT,
              matches=lambda reading, candidate, page, business: reading.alignment_lowest and reading.band['page_extendable'] == 'no',
              reason=lambda reading, candidate, page, business: (
                  f'page does not cover the topic (content_alignment {reading.alignment:.2f}/3) and cannot be extended '
                  f'({_noul_no_detail(reading, "page_extendable")})')),
    RejectRow('R10', RejectionCode.LOW_CONVERSION,
              matches=lambda reading, candidate, page, business: (
                  is_commercial_page(page, business) and candidate.kind in (KeywordKind.PRIMARY, KeywordKind.SECONDARY)
                  and reading.conversion is not None and reading.conversion < jev_question_catalog.SCORE_LOWEST_MAX),
              reason=lambda reading, candidate, page, business: (
                  f'research-only search on a commercial {reading.page_type} page '
                  f'(conversion_potential {reading.conversion:.2f}/3)')),
)


def rejection_reasons(reading: JevAnswerReading, candidate: KeywordCandidate, page: PageBrief,
                      business: BusinessProfile) -> list[tuple[RejectionCode, str]]:
    """Rows R1-R10: every matching REJECT_ROWS row contributes (code, reason), in table order."""
    return [(row.code, row.reason(reading, candidate, page, business))
            for row in REJECT_ROWS if row.matches(reading, candidate, page, business)]


def unsettled_questions(reading: JevAnswerReading) -> list[str]:
    """Row V1's questions: the KEY_NOULS in the UNSETTLED band, then the kind Noul, then page_extendable (lowest alignment)."""
    band, kind_noul = reading.band, reading.kind_noul
    unsettled = [q for q in jev_question_catalog.KEY_NOULS if band[q] == 'unsettled']
    if kind_noul and band[kind_noul] == 'unsettled':
        unsettled.append(kind_noul)
    if reading.alignment_lowest and band['page_extendable'] == 'unsettled':
        unsettled.append('page_extendable')
    return unsettled


# Every matching row contributes its reason, in this order.
REVIEW_ROWS = (
    ReviewRow('V1', matches=lambda reading: bool(unsettled_questions(reading)),
              reason=lambda reading: (
                  'unsettled: ' + ', '.join(_fmt(q, _noul_answer(reading.answers, q)) for q in unsettled_questions(reading))
                  + f' (between {jev_question_catalog.NOUL_NO} and {jev_question_catalog.NOUL_YES})')),
    ReviewRow('V2', matches=lambda reading: reading.band['intent_clear'] == 'no',
              reason=lambda reading: f'search purpose ambiguous ({_fmt("intent_clear", _noul_answer(reading.answers, "intent_clear"))})'),
    ReviewRow('V3', matches=lambda reading: (
                  not reading.with_serp and reading.user_intent not in reading.allowed and reading.band['intent_clear'] != 'yes'),
              reason=lambda reading: (
                  f'user intent "{reading.user_intent}" may not fit a {reading.page_type} page and there is no SERP to confirm')),
    ReviewRow('V4', matches=lambda reading: (
                  reading.with_serp and reading.user_intent not in reading.allowed and reading.serp_intent in reading.allowed),
              reason=lambda reading: (
                  f'user intent "{reading.user_intent}" disagrees with SERP intent "{reading.serp_intent}" '
                  f'for a {reading.page_type} page')),
)


def review_reasons(reading: JevAnswerReading) -> list[str]:
    """Rows V1-V4: the reasons (every matching REVIEW_ROWS row, in table order) a keyword with no REJECT row still
    needs human review."""
    return [row.reason(reading) for row in REVIEW_ROWS if row.matches(reading)]


def decide(candidate: KeywordCandidate, evidence: KeywordEvidence, page: PageBrief, business: BusinessProfile,
           hits: list[GateHit], answers: dict | None, *, mode: str, model: str | None = None,
           error: str | None = None, payload_ref: str | None = None) -> JudgeVerdict:
    """Rows E1, H1, R1-R10, V1-V5, A1 for one keyword. `answers` = {qid: answer} without the k<i>__ prefix."""
    soft = [h for h in hits if not h.hard]
    factors = factor_scores(evidence, answers, tail=candidate.tail)
    score, unknown = composite_score(factors)
    judgments = {'mode': mode, 'model': model, 'question_set': jev_question_catalog.QUESTION_SET_VERSION, 'unknown_factors': unknown,
                 **(answers or {})}
    common = dict(factors=factors, score=score, judgments=judgments, payload_ref=payload_ref)

    with_serp = jev_question_catalog.has_serp(evidence)
    if mode == 'jev':
        missing = [q for q in required_questions(with_serp) if q not in (answers or {})]
        if error or missing:   # E1
            detail = error or f'missing answers: {", ".join(missing)}'
            judgments['error'] = detail
            return _verdict(candidate, Decision.REVIEW, codes=[RejectionCode.JUDGE_ERROR],
                            reasons=[f'judge_error: Jev call failed, needs a rerun or human review ({detail})'], **common)
    else:                      # H1
        reasons = ['TypeSafe not configured (heuristic-no-jev): intent and relevance need human review']
        reasons += [f'{h.code.value}: {h.reason}' for h in soft]
        return _verdict(candidate, Decision.REVIEW, codes=[h.code for h in soft], reasons=reasons, **common)

    reading = JevAnswerReading.read(candidate, page, answers, with_serp)
    rejects = rejection_reasons(reading, candidate, page, business)
    if rejects:
        codes = list(dict.fromkeys(code for code, _ in rejects))
        return _verdict(candidate, Decision.REJECT, codes=codes,
                        reasons=[f'{code.value}: {reason}' for code, reason in rejects], **common)

    review = review_reasons(reading)
    if review or soft:                                                                                # V5
        return _verdict(candidate, Decision.REVIEW, codes=[h.code for h in soft],
                        reasons=[f'review: {r}' for r in review] + [f'{h.code.value}: {h.reason}' for h in soft],
                        **common)

    note = f'accepted: composite {score}' + (f' (unknown, excluded: {", ".join(unknown)})' if unknown else '')
    return _verdict(candidate, Decision.ACCEPT, reasons=[note], **common)                             # A1


# ---------------------------------------------------------------- quota fill (Q1, Q2)
_ROLE_TARGET = {
    'primary': lambda t: t.primary, 'secondary': lambda t: t.secondary, 'question': lambda t: t.question,
    'conversational': lambda t: t.conversational, 'short_tail': lambda t: t.short_tail,
}


def _existing_role(record: KeywordRecord) -> str:
    if record.final_status in _ROLE_TARGET:
        return record.final_status
    kind = (record.verdict.assigned_kind if record.verdict and record.verdict.assigned_kind else record.candidate.kind)
    return kind.value


def _roles_for(candidate: KeywordCandidate, targets: ResearchTargets) -> list[str]:
    if candidate.tail is Tail.SHORT:
        if targets.short_tail <= 0:
            return []
        return ['primary', 'short_tail'] if candidate.kind is KeywordKind.PRIMARY else ['short_tail']
    if candidate.kind is KeywordKind.PRIMARY:
        return ['primary', 'secondary']
    return [candidate.kind.value]


def fill_quota(items: list[tuple[KeywordCandidate, JudgeVerdict]], targets: ResearchTargets,
               accepted: list[KeywordRecord], page_id: str) -> None:
    """Mutates verdicts in place: pre-quota ACCEPTs get assigned_kind, or become REJECT QUOTA_FULL / DUPLICATE."""
    existing = accepted_on_page(accepted, page_id)
    remaining = {role: fn(targets) for role, fn in _ROLE_TARGET.items()}
    for record in existing:
        role = _existing_role(record)
        remaining[role] = remaining.get(role, 0) - 1
    taken = {keyword_key(r.candidate.keyword): r.candidate.keyword for r in existing}

    ranked = sorted((pair for pair in items if pair[1].decision is Decision.ACCEPT),
                    key=lambda pair: (-(pair[1].composite_score or 0), pair[0].keyword))
    for candidate, verdict in ranked:
        key = keyword_key(candidate.keyword)
        if key in taken:                                                                              # Q2
            verdict.decision = Decision.REJECT
            verdict.rejection_codes.append(RejectionCode.DUPLICATE)
            verdict.reasons.append(f'duplicate_or_variant: same normalized terms as "{taken[key]}" '
                                   f'(scored higher or accepted earlier)')
            continue
        roles = _roles_for(candidate, targets)
        role = next((r for r in roles if remaining.get(r, 0) > 0), None)
        if role is None:                                                                              # Q1
            verdict.decision = Decision.REJECT
            verdict.rejection_codes.append(RejectionCode.QUOTA_FULL)
            if not roles:
                verdict.reasons.append('quota_full: short-tail quota is 0 (long-tail focus; raise targets.short_tail)')
            else:
                limits = ', '.join(f'{r} {_ROLE_TARGET[r](targets)}' for r in roles)
                verdict.reasons.append(f'quota_full: valid (composite {verdict.composite_score}) but page already has '
                                       f'enough ({limits})')
            continue
        remaining[role] -= 1
        taken[key] = candidate.keyword
        verdict.assigned_kind = KeywordKind.SECONDARY if role == 'secondary' else (
            KeywordKind.PRIMARY if role == 'primary' else candidate.kind)
        verdict.judgments['role'] = role
        verdict.reasons.append(f'role: {role}')
