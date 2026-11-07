"""PublisherCredibilityEvaluator: weighted opportunity score + confidence + separate risk assessment, all explained.

    score       = 100 * sum(weight * value for factors WITH data) / sum(weight of factors WITH data)
    confidence  = sum(weight of factors WITH data) / sum(all weights)

Example: topical relevance 0.9 (w .30), editorial quality 0.8 (w .20), trust 0.7 (w .10), the three provider-based
factors unknown -> score = 100 * (.27 + .16 + .07) / .60 = 83.3, confidence = .60. The same prospect with a
backlink provider configured gets a score over all six factors and confidence 1.0.

The score never hides risk: RiskAssessment is computed separately (spam_risk_rules.py) and the prioritizer lets a
critical or high risk override any score. Missing factors are listed in `missing_data`; disagreeing metrics in
`conflicts`. Curated platforms (citations, communities) are not scored as publishers at all: their next step is an
eligibility check or a community-rules check, which `reasons` says.
"""

from __future__ import annotations

from seo_agents.off_page_seo.off_page_domain_models import (CredibilityEvaluation, EvidenceKind, OpportunityType,
                                                            RiskAssessment, RiskLevel)
from seo_agents.off_page_seo.opportunity_evaluation.credibility_factor_scorers import (FACTOR_SCORERS_IN_REPORT_ORDER,
                                                                                        authority_conflict)
from seo_agents.off_page_seo.opportunity_evaluation.spam_risk_rules import SpamRiskAssessor

CURATED_TYPES = {OpportunityType.BUSINESS_CITATION, OpportunityType.COMMUNITY_DISTRIBUTION}


class PublisherCredibilityEvaluator:
    """Tool: evaluate(opportunity, profile) -> CredibilityEvaluation."""

    def __init__(self, weights, risk_assessor=None):
        self.weights = weights
        self.risk_assessor = risk_assessor or SpamRiskAssessor()

    def evaluate(self, opportunity, profile):
        if opportunity.type in CURATED_TYPES and all(e.kind == EvidenceKind.CURATED_REFERENCE for e in opportunity.evidence):
            return CredibilityEvaluation(score=None, confidence=0.0, factors=[], risk=RiskAssessment(RiskLevel.LOW),
                                         missing_data=['not a publisher: curated platform'],
                                         reasons=[('curated, legitimate platform; the value depends on eligibility and on '
                                                  'following the platform rules, not on a publisher score')])
        factors = [scorer(opportunity, profile, self.weights.get(name, 0.0)) for name, scorer in FACTOR_SCORERS_IN_REPORT_ORDER]
        known = [f for f in factors if f.value is not None and f.weight > 0]
        known_weight = sum(f.weight for f in known)
        total_weight = sum(f.weight for f in factors) or 1.0
        score = round(100 * sum(f.weight * f.value for f in known) / known_weight, 1) if known_weight else None
        risk = self.risk_assessor.assess(opportunity, factors, profile)
        conflicts = [c for c in [authority_conflict(opportunity)] if c]
        reasons = [f'{f.name} {round(f.value * 100)}/100 (weight {f.weight})' for f in sorted(known, key=lambda f: -f.weight * f.value)]
        reasons += [f'risk {finding.level.value}: {finding.reason}' for finding in risk.findings]
        if opportunity.details.get('inspection_error'):
            reasons.append('prospect page could not be inspected: ' + opportunity.details['inspection_error'])
        return CredibilityEvaluation(score=score, confidence=round(known_weight / total_weight, 3), factors=factors, risk=risk,
                                     missing_data=[f.name for f in factors if f.value is None], conflicts=conflicts,
                                     reasons=reasons)
