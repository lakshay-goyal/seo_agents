"""OpportunityPrioritizer: the action category of every opportunity (first matching rule) and its priority.

ACTION_RULES_IN_PRIORITY_ORDER (shared/workflow_support/ordered_rule_chain.py): the first rule that matches decides.
Risk comes first, so no score can outvote a spam finding:

     1 rejected                          critical risk (link selling, hacked content, hidden links, parked, link farm)
     2 rejected                          the page already links to the client (nothing to ask for)
     3 manual_review                     high risk
     4 manual_review                     conflicting authority metrics
     5 manual_review                     community distribution (a person who knows the community must decide)
     6 requires_additional_verification  business citation (eligibility + NAP check first)
     7 requires_additional_verification  ambiguous brand mention
     8 requires_additional_verification  confidence below SEO minimum (too little data), or page not inspected
     9 rejected                          known low value (score below minimum with enough data)
    10 requires_new_content_research     no client page fits (similarity < weak_match), or PR without an asset
    11 requires_content_improvement      a page fits only loosely (similarity < strong_match)
    12 ready_for_outreach                score >= ready_score
    -- otherwise manual_review (fits, low risk, but the score does not clearly justify the effort)

Priority (higher = earlier) = score/100 * confidence * type value * match strength, with a bonus when a gap
prospect links to several competitors. Effort hours are rough ESTIMATES per type, for planning only.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from seo_agents.off_page_seo.off_page_domain_models import OUTREACH_TYPES, ActionCategory, OpportunityType, RiskLevel
from seo_agents.shared.workflow_support.ordered_rule_chain import first_matching_rule

# How directly each type tends to lead to an editorial reference (heuristic, for ordering only).
TYPE_VALUE = {OpportunityType.UNLINKED_BRAND_MENTION: 1.0, OpportunityType.BROKEN_LINK: 0.9,
              OpportunityType.COMPETITOR_BACKLINK_GAP: 0.85, OpportunityType.RESOURCE_PAGE: 0.8,
              OpportunityType.PARTNERSHIP: 0.8, OpportunityType.DIGITAL_PR: 0.7, OpportunityType.GUEST_CONTRIBUTION: 0.6,
              OpportunityType.BUSINESS_CITATION: 0.5, OpportunityType.COMMUNITY_DISTRIBUTION: 0.4}
# Estimated hours of human work per opportunity (planning estimate, not a measurement).
EFFORT_HOURS_ESTIMATE = {OpportunityType.UNLINKED_BRAND_MENTION: 0.5, OpportunityType.BROKEN_LINK: 1.0,
                         OpportunityType.COMPETITOR_BACKLINK_GAP: 1.5, OpportunityType.RESOURCE_PAGE: 1.0,
                         OpportunityType.PARTNERSHIP: 1.0, OpportunityType.DIGITAL_PR: 6.0,
                         OpportunityType.GUEST_CONTRIBUTION: 8.0, OpportunityType.BUSINESS_CITATION: 1.0,
                         OpportunityType.COMMUNITY_DISTRIBUTION: 0.5}


@dataclass(frozen=True)
class ActionRule:
    category: ActionCategory
    matches: Callable
    reason: Callable


def risk_level(o):
    return o.evaluation.risk.level if o.evaluation else RiskLevel.LOW


def similarity(o):
    return o.match.similarity if o.match else 0.0


def risk_reasons(o, level):
    return '; '.join(f.reason for f in o.evaluation.risk.findings if f.level == level)


ACTION_RULES_IN_PRIORITY_ORDER = (
    ActionRule(ActionCategory.REJECTED, lambda o, s: risk_level(o) == RiskLevel.CRITICAL,
               lambda o, s: 'critical risk: ' + risk_reasons(o, RiskLevel.CRITICAL)),
    ActionRule(ActionCategory.REJECTED, lambda o, s: bool(o.details.get('already_links_to_client')),
               lambda o, s: 'the page already links to the client site'),
    ActionRule(ActionCategory.MANUAL_REVIEW, lambda o, s: risk_level(o) == RiskLevel.HIGH,
               lambda o, s: 'high risk: ' + risk_reasons(o, RiskLevel.HIGH)),
    ActionRule(ActionCategory.MANUAL_REVIEW, lambda o, s: bool(o.evaluation and o.evaluation.conflicts),
               lambda o, s: 'conflicting data: ' + '; '.join(o.evaluation.conflicts)),
    ActionRule(ActionCategory.MANUAL_REVIEW, lambda o, s: o.type == OpportunityType.COMMUNITY_DISTRIBUTION,
               lambda o, s: 'community sharing needs a person who follows the community rules'),
    ActionRule(ActionCategory.REQUIRES_ADDITIONAL_VERIFICATION, lambda o, s: o.type == OpportunityType.BUSINESS_CITATION,
               lambda o, s: 'verify eligibility, existing listing and identical name / address / phone first'),
    ActionRule(ActionCategory.REQUIRES_ADDITIONAL_VERIFICATION, lambda o, s: bool(o.details.get('ambiguous_brand')),
               lambda o, s: 'confirm the mention refers to this brand'),
    ActionRule(ActionCategory.REQUIRES_ADDITIONAL_VERIFICATION,
               lambda o, s: o.type in OUTREACH_TYPES and (not o.evaluation or o.evaluation.confidence < s.minimum_confidence
                                                          or not o.page_signals),
               lambda o, s: ('too little data to judge (confidence ' + str(o.evaluation.confidence if o.evaluation else 0)
                             + '; missing ' + ', '.join(o.evaluation.missing_data if o.evaluation else []) + ')')),
    ActionRule(ActionCategory.REJECTED,
               lambda o, s: bool(o.evaluation and o.evaluation.score is not None and o.evaluation.score < s.minimum_score),
               lambda o, s: f'low value: score {o.evaluation.score} < {s.minimum_score}'),
    ActionRule(ActionCategory.REQUIRES_NEW_CONTENT_RESEARCH,
               lambda o, s: similarity(o) < s.weak_match or (o.type == OpportunityType.DIGITAL_PR
                                                             and o.details.get('has_linkable_asset') is False),
               lambda o, s: (f'no client page fits (best similarity {similarity(o)}); '
                             + (o.details.get('content_idea') or 'research content that genuinely serves this reference'))),
    ActionRule(ActionCategory.REQUIRES_CONTENT_IMPROVEMENT, lambda o, s: similarity(o) < s.strong_match,
               lambda o, s: f'the best client page fits only loosely (similarity {similarity(o)}); improve it before pitching'),
    ActionRule(ActionCategory.READY_FOR_OUTREACH,
               lambda o, s: bool(o.evaluation and o.evaluation.score is not None and o.evaluation.score >= s.ready_score),
               lambda o, s: f'score {o.evaluation.score}, risk {risk_level(o).value}, page match {similarity(o)}'),
)


class OpportunityPrioritizer:
    """Tool: prioritize(opportunity, settings) -> (ActionCategory, [reason], priority)."""

    def classify(self, opportunity, settings):
        rule = first_matching_rule(ACTION_RULES_IN_PRIORITY_ORDER, opportunity, settings)
        if rule is None:
            score = opportunity.evaluation.score if opportunity.evaluation else None
            return ActionCategory.MANUAL_REVIEW, [f'fits and low risk, but score {score} is below {settings.ready_score}']
        return rule.category, [rule.reason(opportunity, settings)]

    def priority(self, opportunity):
        if opportunity.action == ActionCategory.REJECTED:
            return 0.0
        evaluation = opportunity.evaluation
        score = (evaluation.score if evaluation and evaluation.score is not None else 50.0) / 100
        confidence = evaluation.confidence if evaluation and evaluation.score is not None else 0.5
        bonus = 0.1 * max(0, len(opportunity.details.get('links_to_competitors') or []) - 1)
        match = max(similarity(opportunity), 0.05)
        return round(score * confidence * TYPE_VALUE.get(opportunity.type, 0.5) * min(1.0, 0.5 + match) + bonus, 4)

    def prioritize(self, opportunity, settings):
        category, reasons = self.classify(opportunity, settings)
        opportunity.action, opportunity.action_reasons = category, reasons
        opportunity.priority = self.priority(opportunity)
        opportunity.details['effort_hours_estimate'] = EFFORT_HOURS_ESTIMATE.get(opportunity.type)
        return category, reasons, opportunity.priority
