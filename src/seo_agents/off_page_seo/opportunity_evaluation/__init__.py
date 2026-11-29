"""From candidates to decisions, deterministically and with every reason recorded.

    opportunity_deduplicator.py         OpportunityDeduplicator: merge duplicates, keep all evidence
    topical_relevance.py                bag-of-words cosine similarity + shared terms
    credibility_factor_scorers.py       the six weighted factors (None = unknown, never 0)
    spam_risk_rules.py                  SpamRiskAssessor: critical / high / medium findings
    publisher_credibility_evaluator.py  PublisherCredibilityEvaluator: score, confidence, risk, missing data, conflicts
    opportunity_matcher.py              OpportunityMatcher: the client page that genuinely fits
    opportunity_prioritizer.py          OpportunityPrioritizer: action category (ordered rules) + priority + effort estimate
"""
