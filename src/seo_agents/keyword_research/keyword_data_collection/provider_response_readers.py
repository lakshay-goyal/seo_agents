"""Small helpers shared by KeywordDataAggregator and the enrichment strategies to read provider answers.

    provider_provenance()       the Provenance of one provider call (provider, endpoint, time, location, language)
    record_provider_failure()   log a provider error and append it to the errors of every affected keyword
    intent_from_label() / labs_intent() a provider intent label -> keyword_domain_models.Intent (None when unknown)
    volume_kd_note()            '(volume N, kd N)' rationale fragment of a DataForSEO labs item
"""

from __future__ import annotations

from seo_agents.shared.workflow_support.utc_timestamp import utc_now_iso_with_z_suffix
from seo_agents.keyword_research.keyword_domain_models import Intent, KeywordEvidence, Market, Provenance
from seo_agents.shared.workflow_support.step_logger import log


def provider_provenance(provider: str, endpoint: str, market: Market | None, *, location=None) -> Provenance:
    return Provenance(provider=provider, endpoint=endpoint, retrieved_at=utc_now_iso_with_z_suffix(),
                      location=location if location is not None else (market.location_code if market else None),
                      language=market.language_code if market else None)


def record_provider_failure(evidence: dict[str, KeywordEvidence], keys, provider: str, error: Exception):
    message = provider + ': ' + str(error)
    log('keyword providers: ' + message)
    for key in keys:
        evidence[key].errors.append(message)


def intent_from_label(label) -> Intent | None:
    """The Intent enum for a provider label (case-insensitive), or None when unknown."""
    try:
        return Intent(str(label).lower()) if label else None
    except ValueError:
        return None


def labs_intent(item: dict) -> Intent | None:
    """Main intent of a DataForSEO labs item."""
    return intent_from_label((item.get('search_intent_info') or {}).get('main_intent'))


def volume_kd_note(item: dict) -> str:
    """'(volume N, kd N)' rationale fragment of a DataForSEO labs item."""
    return ('(volume ' + str((item.get('keyword_info') or {}).get('search_volume')) + ', kd '
            + str((item.get('keyword_properties') or {}).get('keyword_difficulty')) + ')')
