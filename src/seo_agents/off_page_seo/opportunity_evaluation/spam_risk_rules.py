"""Spam and compliance risk rules: explicit, auditable conditions that override any score.

Each rule is (code, level, test). test(opportunity, factors, profile) returns a reason string when the rule fires.
ALL rules are evaluated (unlike a first-match chain) because a reviewer needs every finding; the assessment level is
the highest level that fired.

    critical  -> the prospect is REJECTED whatever its score (link selling, hacked / spam content, hidden links,
                 parked domain, link-farm footprint)
    high      -> MANUAL REVIEW whatever its score (accepts unrelated niches, commercial anchor pattern, high
                 third-party spam score, link directory)
    medium    -> shown to the reviewer, does not block (authoritative but off-topic, noindex page, ambiguous mention,
                 competitor link was sponsored, no transparency)

Grounding: Google's spam policies (developers.google.com/search/docs/essentials/spam-policies) list buying or
selling links that pass ranking credit, excessive link exchanges, automated link building, low-quality directory
links, keyword-rich hidden links, and site reputation abuse. These rules look for the visible footprints of those
practices; they are heuristics for prioritisation, not a verdict about any website.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from seo_agents.off_page_seo.off_page_domain_models import RiskAssessment, RiskFinding, RiskLevel


@dataclass(frozen=True)
class SpamRiskRule:
    code: str
    level: RiskLevel
    test: Callable


def factor_value(factors, name):
    for factor in factors:
        if factor.name == name:
            return factor.value
    return None


def signals(opportunity):
    return opportunity.page_signals or {}


def spam_terms_off_topic(opportunity, factors, profile):
    terms = signals(opportunity).get('spam_vocabulary') or []
    vocabulary = profile.topic_vocabulary().lower()
    off_topic = [t for t in terms if t not in vocabulary]
    relevance = factor_value(factors, 'topical_relevance')
    if off_topic and (relevance is None or relevance < 0.5):
        return 'spam / hacked-site vocabulary unrelated to the topic: ' + ', '.join(off_topic[:4])
    return None


def provider_spam_score(opportunity):
    metrics = opportunity.provider_metrics
    value = metrics.get('backlinks_spam_score')
    value = metrics.get('backlink_spam_score') if value is None else value
    return value if isinstance(value, (int, float)) and not isinstance(value, bool) else None


SPAM_RISK_RULES = (
    SpamRiskRule('link_selling', RiskLevel.CRITICAL, lambda o, f, p: (
        'page offers paid links: ' + '; '.join(signals(o)['link_selling_phrases'][:3])) if signals(o).get('link_selling_phrases') else None),
    SpamRiskRule('hacked_or_spam_content', RiskLevel.CRITICAL, spam_terms_off_topic),
    SpamRiskRule('hidden_outbound_links', RiskLevel.CRITICAL, lambda o, f, p: (
        f'{signals(o)["hidden_external_links"]} hidden links to other sites') if signals(o).get('hidden_external_links', 0) >= 3 else None),
    SpamRiskRule('parked_domain', RiskLevel.CRITICAL, lambda o, f, p: 'parked / for-sale domain' if signals(o).get('parked_domain') else None),
    SpamRiskRule('link_farm_footprint', RiskLevel.CRITICAL, lambda o, f, p: (
        'link-farm footprint: dense outbound links to many domains with commercial anchors')
        if signals(o).get('external_links_per_100_words', 0) > 10 and signals(o).get('external_domain_count', 0) > 50
        and signals(o).get('commercial_anchor_share', 0) > 0.2 else None),
    SpamRiskRule('accepts_unrelated_niches', RiskLevel.HIGH, lambda o, f, p: (
        'contribution page accepts unrelated niches (casino, CBD, essays, ...)') if signals(o).get('accepts_unrelated_niches') else None),
    SpamRiskRule('commercial_anchor_pattern', RiskLevel.HIGH, lambda o, f, p: (
        f'{int(signals(o)["commercial_anchor_share"] * 100)}% of outbound anchors are commercial, e.g. '
        + ', '.join(signals(o).get('commercial_anchor_examples') or [])[:120])
        if signals(o).get('commercial_anchor_share', 0) >= 0.3 and signals(o).get('external_link_count', 0) >= 10 else None),
    SpamRiskRule('high_provider_spam_score', RiskLevel.HIGH, lambda o, f, p: (
        f'third-party spam score {provider_spam_score(o)}/100') if (provider_spam_score(o) or 0) >= 60 else None),
    SpamRiskRule('link_directory', RiskLevel.HIGH, lambda o, f, p: (
        'link directory ("submit your site"): low-quality directory links are link spam') if signals(o).get('directory_like') else None),
    SpamRiskRule('elevated_provider_spam_score', RiskLevel.MEDIUM, lambda o, f, p: (
        f'third-party spam score {provider_spam_score(o)}/100') if 30 <= (provider_spam_score(o) or 0) < 60 else None),
    SpamRiskRule('high_authority_irrelevant', RiskLevel.MEDIUM, lambda o, f, p: (
        'high third-party authority but topically unrelated: a link would not help this audience')
        if (factor_value(f, 'organic_visibility') or 0) >= 0.6 and factor_value(f, 'topical_relevance') is not None
        and factor_value(f, 'topical_relevance') < 0.2 else None),
    SpamRiskRule('page_noindex', RiskLevel.MEDIUM, lambda o, f, p: (
        'prospect page is noindex: a link there is not seen by search engines (referral value only)')
        if 'noindex' in (signals(o).get('meta_robots') or []) else None),
    SpamRiskRule('ambiguous_brand_mention', RiskLevel.MEDIUM, lambda o, f, p: (
        'the brand name is a common word and the page gives no other sign it means this site')
        if o.details.get('ambiguous_brand') else None),
    SpamRiskRule('competitor_link_sponsored', RiskLevel.MEDIUM, lambda o, f, p: (
        'the competitor link here is marked sponsored (a paid placement, not an editorial gap)')
        if 'sponsored' in [str(a).lower() for a in o.details.get('competitor_link_attributes') or []] else None),
    SpamRiskRule('no_transparency', RiskLevel.MEDIUM, lambda o, f, p: (
        'no author, about or contact information found')
        if signals(o) and not signals(o).get('has_author') and not any((signals(o).get('trust_links') or {}).values()) else None),
)


class SpamRiskAssessor:
    """Tool: assess(opportunity, factors, profile) -> RiskAssessment (every finding, level = the highest)."""

    rules = SPAM_RISK_RULES

    def assess(self, opportunity, factors, profile):
        findings = []
        for rule in self.rules:
            reason = rule.test(opportunity, factors, profile)
            if reason:
                findings.append(RiskFinding(rule.code, rule.level, reason, evidence=[opportunity.prospect_url or opportunity.prospect_domain]))
        level = max((f.level for f in findings), key=lambda level: level.rank, default=RiskLevel.LOW)
        return RiskAssessment(level=level, findings=findings)
