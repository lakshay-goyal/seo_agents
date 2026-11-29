"""Deterministic hard filters that run BEFORE any Jev call (cheap, auditable, metric-only).

A hard gate hit -> Decision.REJECT without asking Jev. A soft flag (MISSING_DATA) -> the keyword is still judged by
Jev but its decision is capped at Decision.REVIEW. Unknown metrics (None) never trigger a gate.

Kind exemptions (documented business choices):
  * CONVERSATIONAL (GEO prompts) have no measurable search volume by nature: exempt from LOW_VOLUME and MISSING_DATA.
  * QUESTION / CONVERSATIONAL target answer boxes and AI answers, which live on zero-click SERPs: exempt from ZERO_CLICK.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from seo_agents.keyword_research.keyword_domain_models import (BusinessProfile, KeywordCandidate, KeywordEvidence,
                                                               KeywordKind, KeywordRecord, RejectionCode,
                                                               ResearchTargets, Tail)
from seo_agents.shared.workflow_support.url_host_names import host_without_www

DECLINING_LOW_VOLUME = 100          # declining trend is only fatal when volume is also below this
ZERO_CLICK_MAX = 0.25               # click_opportunity below this -> SERP features absorb the clicks
SERP_AUTHORITY_MAX = 0.7            # serp_authority_share >= this -> top-10 dominated by high-authority domains
LOW_AUTHORITY_LEVELS = {'low'}      # site authority levels for which SERP_DOMINATED applies

REJECTION_GATE_STOPWORDS = {'a', 'an', 'the', 'for', 'to', 'of', 'in', 'on', 'and', 'with', 'my', 'your', 'is', 'are', 'how', 'what',
                            'do', 'does', 'i', 'can', 'best'}
_TOKEN = re.compile(r"[a-z0-9]+(?:'[a-z]+)?")


@dataclass
class GateHit:
    code: RejectionCode
    reason: str
    hard: bool = True               # False = soft flag, decision capped at REVIEW


# ---------------------------------------------------------------- normalization (duplicates / variants)
def _stem(token: str) -> str:
    """Light plural folding (shoes->shoe, boxes->box, agencies->agency, classes->class); 'business'/'status' kept."""
    if len(token) <= 3:
        return token
    if token.endswith('ies'):
        return token[:-3] + 'y'
    if token.endswith(('sses', 'xes', 'zes', 'ches', 'shes')):
        return token[:-2]
    if token.endswith('s') and not token.endswith(('ss', 'us', 'is')):
        return token[:-1]
    return token


def keyword_key(keyword: str) -> frozenset[str]:
    """Normalized token set: lowercase, stopwords dropped, plurals stemmed, order ignored."""
    tokens = [_stem(t.replace("'", '')) for t in _TOKEN.findall(keyword.lower())]
    meaningful = [t for t in tokens if t not in REJECTION_GATE_STOPWORDS]
    return frozenset(meaningful or tokens)


# ---------------------------------------------------------------- provenance in reasons
def cite(evidence: KeywordEvidence, name: str) -> str:
    metric = evidence.metrics.get(name)
    if metric is None or metric.provenance is None:
        return ''
    p = metric.provenance
    return f' ({p.provider}, {str(p.retrieved_at)[:10]})'


def _competitor_terms(business: BusinessProfile) -> list[str]:
    terms = [t.lower().strip() for t in business.excluded_terms if t and t.strip()]
    for domain in business.competitors:
        host = host_without_www(re.sub(r'^https?://', '', domain.lower()).split('/')[0])
        label = host.split('.')[0]
        if len(label) >= 3:
            terms.append(label)
    own = business.brand.lower().strip()
    return [t for t in dict.fromkeys(terms) if t and t != own]


def _contains_term(keyword: str, term: str) -> bool:
    return re.search(r'(?<![a-z0-9])' + re.escape(term) + r'(?![a-z0-9])', keyword.lower()) is not None


def accepted_on_page(accepted: list[KeywordRecord], page_id: str) -> list[KeywordRecord]:
    out = []
    for record in accepted:
        owner = record.mapped_page_id or record.candidate.page_id
        if owner == page_id and record.final_status not in ('rejected', 'review'):
            out.append(record)
    return out


# ---------------------------------------------------------------- the gates
@dataclass(frozen=True)
class GateInputs:
    """Everything the gates read for one candidate; volume, difficulty and GSC impressions are read once up front."""

    candidate: KeywordCandidate
    evidence: KeywordEvidence
    business: BusinessProfile
    targets: ResearchTargets
    accepted: list
    site_authority: str
    volume: object
    kd: object
    impressions: object

    @classmethod
    def read(cls, candidate, evidence, business, targets, accepted, site_authority):
        return cls(candidate, evidence, business, targets, accepted, site_authority,
                   volume=evidence.value('search_volume'), kd=evidence.value('keyword_difficulty'),
                   impressions=evidence.value('gsc_impressions'))


def low_volume_gate(inputs: GateInputs, earlier_hits: list[GateHit]) -> GateHit | None:
    """LOW_VOLUME: volume below targets.min_volume (CONVERSATIONAL exempt; enough GSC impressions rescue it)."""
    volume, targets, kind = inputs.volume, inputs.targets, inputs.candidate.kind
    if (targets.min_volume is not None and volume is not None and volume < targets.min_volume
            and kind is not KeywordKind.CONVERSATIONAL and not (inputs.impressions and inputs.impressions >= targets.min_volume)):
        return GateHit(RejectionCode.LOW_VOLUME,
                       f'search volume {volume}/month < min {targets.min_volume}{cite(inputs.evidence, "search_volume")}')
    return None


def high_difficulty_gate(inputs: GateInputs, earlier_hits: list[GateHit]) -> GateHit | None:
    """HIGH_DIFFICULTY: KD above the tail's maximum (short tail has its own maximum)."""
    candidate, targets, kd = inputs.candidate, inputs.targets, inputs.kd
    max_kd = targets.max_difficulty_short_tail if candidate.tail is Tail.SHORT else targets.max_difficulty
    if max_kd is not None and kd is not None and kd > max_kd:
        return GateHit(RejectionCode.HIGH_DIFFICULTY,
                       f'KD {kd:g} > max {max_kd} for {candidate.tail.value} tail{cite(inputs.evidence, "keyword_difficulty")}')
    return None


def declining_trend_gate(inputs: GateInputs, earlier_hits: list[GateHit]) -> GateHit | None:
    """DECLINING_TREND: a declining trend AND volume below DECLINING_LOW_VOLUME."""
    trend = inputs.evidence.value('trend_direction')
    volume = inputs.volume
    if trend == 'declining' and volume is not None and volume < DECLINING_LOW_VOLUME:
        return GateHit(RejectionCode.DECLINING_TREND,
                       f'trend declining{cite(inputs.evidence, "trend_direction")} with only {volume}/month '
                       f'(< {DECLINING_LOW_VOLUME})')
    return None


def competitor_brand_gate(inputs: GateInputs, earlier_hits: list[GateHit]) -> GateHit | None:
    """COMPETITOR_BRAND: the keyword contains a competitor label or an excluded term (the first one found is cited)."""
    for term in _competitor_terms(inputs.business):
        if _contains_term(inputs.candidate.keyword, term):
            return GateHit(RejectionCode.COMPETITOR_BRAND, f'contains competitor/excluded term "{term}"')
    return None


def duplicate_gate(inputs: GateInputs, earlier_hits: list[GateHit]) -> GateHit | None:
    """DUPLICATE: the keyword, or a variant of it (same keyword_key), is already accepted on this page."""
    candidate = inputs.candidate
    key = keyword_key(candidate.keyword)
    for record in accepted_on_page(inputs.accepted, candidate.page_id):
        if record.candidate.keyword != candidate.keyword and keyword_key(record.candidate.keyword) == key:
            return GateHit(RejectionCode.DUPLICATE, f'variant of already accepted "{record.candidate.keyword}" on this page')
        if record.candidate.keyword == candidate.keyword:
            return GateHit(RejectionCode.DUPLICATE, 'already accepted for this page')
    return None


def zero_click_gate(inputs: GateInputs, earlier_hits: list[GateHit]) -> GateHit | None:
    """ZERO_CLICK: click opportunity below ZERO_CLICK_MAX for a PRIMARY / SECONDARY keyword."""
    evidence = inputs.evidence
    click = evidence.value('click_opportunity')
    if (click is not None and click < ZERO_CLICK_MAX
            and inputs.candidate.kind in (KeywordKind.PRIMARY, KeywordKind.SECONDARY)):
        features = ', '.join(evidence.serp.features[:4]) if evidence.serp and evidence.serp.features else 'SERP features'
        return GateHit(RejectionCode.ZERO_CLICK,
                       f'click opportunity {click:.2f} < {ZERO_CLICK_MAX} ({features}){cite(evidence, "click_opportunity")}')
    return None


def serp_dominated_gate(inputs: GateInputs, earlier_hits: list[GateHit]) -> GateHit | None:
    """SERP_DOMINATED: high-authority domains hold the top 10 and the site's own authority is low."""
    share = inputs.evidence.value('serp_authority_share')
    site_authority = inputs.site_authority
    if share is not None and share >= SERP_AUTHORITY_MAX and site_authority in LOW_AUTHORITY_LEVELS:
        return GateHit(RejectionCode.SERP_DOMINATED,
                       f'{share:.0%} of top-10 on high-authority domains (>= {SERP_AUTHORITY_MAX:.0%}) and site '
                       f'authority is {site_authority}{cite(inputs.evidence, "serp_authority_share")}')
    return None


def missing_data_soft_flag(inputs: GateInputs, earlier_hits: list[GateHit]) -> GateHit | None:
    """MISSING_DATA (soft, hard=False): volume, KD and impressions all unknown and no hard gate fired before it."""
    evidence = inputs.evidence
    if (inputs.volume is None and inputs.kd is None and not inputs.impressions
            and inputs.candidate.kind is not KeywordKind.CONVERSATIONAL and not any(h.hard for h in earlier_hits)):
        detail = '; provider errors: ' + '; '.join(evidence.errors[:2]) if evidence.errors else ''
        return GateHit(RejectionCode.MISSING_DATA, f'volume, difficulty and GSC impressions all unknown{detail}', hard=False)
    return None


# Run order = order of the hits in the result. Each gate is gate(inputs, earlier_hits) -> GateHit | None.
# The last entry is the soft MISSING_DATA flag: it reads the earlier hits (it only fires when no hard gate did).
HARD_GATES = (
    low_volume_gate,
    high_difficulty_gate,
    declining_trend_gate,
    competitor_brand_gate,
    duplicate_gate,
    zero_click_gate,
    serp_dominated_gate,
    missing_data_soft_flag,
)


def run_gates(candidate: KeywordCandidate, evidence: KeywordEvidence, business: BusinessProfile,
              targets: ResearchTargets, accepted: list[KeywordRecord], *, site_authority: str = 'low') -> list[GateHit]:
    """Every HARD_GATES hit for one candidate, in gate order (each gate contributes at most one hit)."""
    inputs = GateInputs.read(candidate, evidence, business, targets, accepted, site_authority)
    hits: list[GateHit] = []
    for gate in HARD_GATES:
        hit = gate(inputs, hits)
        if hit is not None:
            hits.append(hit)
    return hits
