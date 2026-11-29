"""The six credibility factors. Each scorer returns a FactorScore with value 0..1, or None when there is NO data.

    topical_relevance        prospect page text vs the client's topics (cosine of terms, see topical_relevance.py)
    editorial_quality        author / date / substantial text / moderate outbound links / no commercial anchors
    organic_visibility       third-party domain rank estimate (DataForSEO, 0..1000 scale); several estimates are
                             combined by their median and a large spread is reported as a conflict
    audience_geo_relevance   page language vs the target market language; country-code TLD vs the market country
    link_profile_quality     third-party backlink spam score (inverse) and referring domains per referring IP
    trust_transparency       https, about / contact / privacy / editorial-policy links

None is not zero: the evaluator renormalises over the factors that have data and lowers its confidence instead.
That is the whole point of keeping unknown and bad apart: a small blog we could not fetch is not a spam site.

The mapping constants (for example "a cosine of 0.35 already means a strongly related page") are heuristics; they
are named here so they can be read and changed in one place.
"""

from __future__ import annotations

from statistics import median

from seo_agents.off_page_seo.off_page_domain_models import FactorScore
from seo_agents.off_page_seo.opportunity_evaluation.topical_relevance import shared_terms, topical_similarity

STRONG_TOPICAL_COSINE = 0.35        # similarity at which topical relevance is 1.0
FULL_VISIBILITY_RANK = 600          # DataForSEO domain rank (0..1000) treated as fully visible
AUTHORITY_CONFLICT_SPREAD = 0.4     # normalized spread between two authority estimates reported as a conflict
GENERIC_TLDS = ('com', 'org', 'net', 'io', 'co', 'dev', 'app', 'info', 'blog', 'news', 'tech', 'ai')


def opportunity_text(opportunity):
    return opportunity.page_text or opportunity.details.get('reference_text') or opportunity.title or ''


def score_topical_relevance(opportunity, profile, weight):
    text = opportunity_text(opportunity)
    vocabulary = profile.topic_vocabulary()
    if not text.strip() or not vocabulary.strip():
        return FactorScore('topical_relevance', weight, None, notes=['no prospect text or no client topics to compare'])
    similarity = topical_similarity(text, vocabulary)
    terms = shared_terms(text, vocabulary)
    return FactorScore('topical_relevance', weight, round(min(1.0, similarity / STRONG_TOPICAL_COSINE), 3),
                       evidence=['shared topic terms: ' + ', '.join(terms)] if terms else [],
                       notes=[f'cosine similarity {similarity} with the client topic vocabulary'])


def score_editorial_quality(opportunity, profile, weight):
    s = opportunity.page_signals
    if not s:
        return FactorScore('editorial_quality', weight, None, notes=['prospect page not inspected'])
    parts = {'author or byline': 0.25 if s.get('has_author') else 0.0,
             'publication date': 0.2 if s.get('has_publish_date') else 0.0,
             'substantial text': 0.25 if s.get('word_count', 0) >= 600 else 0.12 if s.get('word_count', 0) >= 300 else 0.0,
             'moderate outbound linking': 0.15 if s.get('external_links_per_100_words', 0) <= 3 else 0.0,
             'no commercial anchors': 0.15 if s.get('commercial_anchor_share', 0) < 0.1 else 0.0}
    return FactorScore('editorial_quality', weight, round(sum(parts.values()), 3),
                       evidence=[name for name, value in parts.items() if value],
                       notes=['missing: ' + name for name, value in parts.items() if not value])


def authority_values(metrics):
    estimates = [e.get('domain_rank') for e in metrics.get('authority_estimates') or [] if e.get('domain_rank') is not None]
    if not estimates and metrics.get('domain_rank') is not None:
        estimates = [metrics['domain_rank']]
    return [max(0.0, min(1.0, float(v) / FULL_VISIBILITY_RANK)) for v in estimates
            if isinstance(v, (int, float)) and not isinstance(v, bool)]


def score_organic_visibility(opportunity, profile, weight):
    values = authority_values(opportunity.provider_metrics)
    if not values:
        return FactorScore('organic_visibility', weight, None,
                           notes=['no third-party visibility estimate (backlink / traffic provider not configured)'])
    notes = [f'third-party estimate from {opportunity.provider_metrics.get("source") or "provider"}; not a Google metric']
    if len(values) > 1:
        notes.append(f'{len(values)} estimates, median used')
    return FactorScore('organic_visibility', weight, round(median(values), 3),
                       evidence=[f'domain rank estimate(s): {opportunity.provider_metrics.get("authority_estimates") or opportunity.provider_metrics.get("domain_rank")}'],
                       notes=notes)


def score_audience_geo_relevance(opportunity, profile, weight):
    lang = (opportunity.page_signals or {}).get('lang')
    market_lang = (profile.market_language or '').lower() or None
    country = (profile.market_country or '').lower() or None
    tld = opportunity.prospect_domain.rsplit('.', 1)[-1] if '.' in opportunity.prospect_domain else None
    parts, evidence, notes = [], [], []
    if lang and market_lang:
        match = lang.split('-')[0] == market_lang.split('-')[0]
        parts.append((0.7, 1.0 if match else 0.0))
        evidence.append(f'page language {lang} vs market language {market_lang}')
    else:
        notes.append('page language or market language unknown')
    if tld and country:
        fits = tld in GENERIC_TLDS or tld == country or (country == 'gb' and tld == 'uk')
        parts.append((0.3, 1.0 if fits else 0.3))
        evidence.append(f'TLD .{tld} vs market country {country.upper()}')
    if not parts:
        return FactorScore('audience_geo_relevance', weight, None, notes=notes or ['no market or language data'])
    total = sum(w for w, _ in parts)
    return FactorScore('audience_geo_relevance', weight, round(sum(w * v for w, v in parts) / total, 3), evidence=evidence,
                       notes=notes)


def score_link_profile_quality(opportunity, profile, weight):
    metrics = opportunity.provider_metrics
    spam = metrics.get('backlinks_spam_score')
    if spam is None:
        spam = metrics.get('backlink_spam_score')
    try:
        spam = float(spam) if spam is not None else None
    except (TypeError, ValueError):
        return FactorScore('link_profile_quality', weight, None, notes=[f'unreadable provider spam score {spam!r}'])
    if spam is None:
        return FactorScore('link_profile_quality', weight, None,
                           notes=['no third-party link-profile data (backlink provider not configured)'])
    value = min(1.0, max(0.0, 1.0 - spam / 100))
    return FactorScore('link_profile_quality', weight, round(value, 3), evidence=[f'third-party spam score {spam}/100'],
                       notes=['third-party estimate, not a Google metric'])


def score_trust_transparency(opportunity, profile, weight):
    s = opportunity.page_signals
    if not s:
        return FactorScore('trust_transparency', weight, None, notes=['prospect page not inspected'])
    trust = s.get('trust_links') or {}
    parts = {'https': 0.2 if s.get('https') else 0.0, 'about page': 0.25 if trust.get('about') else 0.0,
             'contact page': 0.25 if trust.get('contact') else 0.0, 'privacy policy': 0.15 if trust.get('privacy') else 0.0,
             'editorial policy': 0.15 if trust.get('editorial_policy') else 0.0}
    return FactorScore('trust_transparency', weight, round(sum(parts.values()), 3),
                       evidence=[name for name, value in parts.items() if value],
                       notes=['missing: ' + name for name, value in parts.items() if not value])


FACTOR_SCORERS_IN_REPORT_ORDER = (
    ('topical_relevance', score_topical_relevance),
    ('editorial_quality', score_editorial_quality),
    ('organic_visibility', score_organic_visibility),
    ('audience_geo_relevance', score_audience_geo_relevance),
    ('link_profile_quality', score_link_profile_quality),
    ('trust_transparency', score_trust_transparency),
)


def authority_conflict(opportunity):
    """A reason string when two authority estimates disagree strongly, or when a 'strong' third-party authority sits on
    a page with link-selling or spam footprints (the metric may be inflated by manipulated links)."""
    values = authority_values(opportunity.provider_metrics)
    if len(values) > 1 and max(values) - min(values) > AUTHORITY_CONFLICT_SPREAD:
        return f'authority estimates disagree ({", ".join(str(round(v, 2)) for v in values)} normalized)'
    s = opportunity.page_signals or {}
    if values and median(values) >= 0.6 and (s.get('link_selling_phrases') or s.get('spam_vocabulary')):
        return 'high third-party authority but the page shows link-selling or spam footprints'
    return None
