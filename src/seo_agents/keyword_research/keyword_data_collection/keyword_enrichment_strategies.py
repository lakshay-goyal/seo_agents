"""One keyword enrichment strategy per metrics provider: each adds that provider's metrics to KeywordEvidence.

    KeywordEnrichmentStrategy        the common interface: enrich(keys, market, evidence) mutates `evidence`
    DataForSeoKeywordEnrichment      keyword overview (volume, difficulty, CPC, competition, intent, monthly searches)
                                     + bulk difficulty / search intent for the keywords the overview left unknown
    GoogleAdsKeywordEnrichment       Keyword Planner historical metrics (search_volume_ads, bids, paid competition);
                                     fills search_volume / ads_competition / monthly_searches only when still unknown
    SearchConsoleKeywordEnrichment   site-wide Search Console impressions / clicks / ctr / position (absent row = unknown)

Rules shared by all: a metric the provider did not return is None (unknown) with the provenance of the call that was
asked, and a provider failure is appended to the errors of every keyword it affected (record_provider_failure).
KeywordEnrichmentStrategyFactory decides which strategies run and in which order.
"""

from __future__ import annotations

from abc import ABC, abstractmethod

from seo_agents.external_service_clients.keyword_data_apis.cached_http_transport import ProviderError
from seo_agents.shared.workflow_support.utc_timestamp import utc_now_iso_with_z_suffix
from seo_agents.external_service_clients.keyword_data_apis.dataforseo_client import EP_DIFFICULTY, EP_INTENT, EP_OVERVIEW
from seo_agents.keyword_research.keyword_domain_models import KeywordEvidence, Market, Metric, Provenance
from seo_agents.keyword_research.keyword_data_collection.provider_response_readers import (intent_from_label,
                                                                                           labs_intent,
                                                                                           provider_provenance,
                                                                                           record_provider_failure)


class KeywordEnrichmentStrategy(ABC):
    """Adds one provider's metrics to the evidence of a batch of normalized keywords."""

    provider_name = ''

    def __init__(self, client):
        """client: the provider client (DataForSEOClient, GoogleAdsKeywordPlannerClient, GoogleSearchConsoleClient)."""
        self.client = client

    @abstractmethod
    def enrich(self, keys: list[str], market: Market, evidence: dict[str, KeywordEvidence]) -> None:
        """Write this provider's metrics (or its error) into evidence[key] for every key."""


class DataForSeoKeywordEnrichment(KeywordEnrichmentStrategy):
    """DataForSEO labs: keyword overview, then difficulty and intent for the keywords the overview did not cover."""

    provider_name = 'dataforseo'

    def enrich(self, keys, market, evidence):
        try:
            overview = self.client.keyword_overview(keys, market)
        except ProviderError as error:
            record_provider_failure(evidence, keys, 'dataforseo', error)
            return
        prov = provider_provenance('dataforseo', EP_OVERVIEW, market)
        missing_kd, missing_intent = [], []
        for key in keys:
            item = overview.get(key) or {}
            info = item.get('keyword_info') or {}
            props = item.get('keyword_properties') or {}
            intent = labs_intent(item)
            monthly = [{'year': m.get('year'), 'month': m.get('month'), 'volume': m.get('search_volume')}
                       for m in info.get('monthly_searches') or []] or None
            m = evidence[key].metrics
            m['search_volume'] = Metric(info.get('search_volume'), prov)
            m['keyword_difficulty'] = Metric(props.get('keyword_difficulty'), prov)
            m['cpc'] = Metric(info.get('cpc'), prov)
            m['ads_competition'] = Metric(info.get('competition'), prov)
            m['provider_intent'] = Metric(intent.value if intent else None, prov)
            m['monthly_searches'] = Metric(monthly, prov)
            if props.get('keyword_difficulty') is None:
                missing_kd.append(key)
            if intent is None:
                missing_intent.append(key)
        if missing_kd:
            try:
                kd = self.client.bulk_keyword_difficulty(missing_kd, market)
                prov_kd = provider_provenance('dataforseo', EP_DIFFICULTY, market)
                for key in missing_kd:
                    if kd.get(key) is not None:
                        evidence[key].metrics['keyword_difficulty'] = Metric(kd[key], prov_kd)
            except ProviderError as error:
                record_provider_failure(evidence, missing_kd, 'dataforseo', error)
        if missing_intent:
            try:
                intents = self.client.search_intent(missing_intent, market)
                prov_in = Provenance('dataforseo', EP_INTENT, utc_now_iso_with_z_suffix(), None, market.language_code)
                for key in missing_intent:
                    intent = intent_from_label((intents.get(key) or {}).get('label'))
                    if intent is not None:
                        evidence[key].metrics['provider_intent'] = Metric(intent.value, prov_in)
            except ProviderError as error:
                record_provider_failure(evidence, missing_intent, 'dataforseo', error)


class GoogleAdsKeywordEnrichment(KeywordEnrichmentStrategy):
    """Google Ads Keyword Planner historical metrics; Ads competition stays paid competition, never difficulty."""

    provider_name = 'google_ads'

    def enrich(self, keys, market, evidence):
        try:
            ads = self.client.historical_metrics(keys, market)
        except ProviderError as error:
            record_provider_failure(evidence, keys, 'google_ads', error)
            return
        prov = provider_provenance('google_ads', 'KeywordPlanIdeaService.generateKeywordHistoricalMetrics', market)
        for key in keys:
            row = ads.get(key) or {}
            m = evidence[key].metrics
            m['search_volume_ads'] = Metric(row.get('search_volume'), prov)
            m['ads_competition_ads'] = Metric(row.get('ads_competition'), prov)
            m['ads_competition_level'] = Metric(row.get('ads_competition_level'), prov)
            m['bid_low'] = Metric(row.get('bid_low'), prov)
            m['bid_high'] = Metric(row.get('bid_high'), prov)
            # Fallbacks only when DataForSEO gave nothing; provenance shows the value came from Ads.
            for name, value in (('search_volume', row.get('search_volume')),
                                ('ads_competition', row.get('ads_competition')),
                                ('monthly_searches', row.get('monthly_searches'))):
                if value is not None and evidence[key].value(name) is None:
                    m[name] = Metric(value, prov)


class SearchConsoleKeywordEnrichment(KeywordEnrichmentStrategy):
    """Google Search Console site-wide query rows: gsc_impressions / gsc_clicks / gsc_ctr / gsc_position."""

    provider_name = 'gsc'

    def enrich(self, keys, market, evidence):
        try:
            rows = self.client.site_queries()
        except ProviderError as error:
            record_provider_failure(evidence, keys, 'gsc', error)
            return
        prov = provider_provenance('gsc', 'searchAnalytics.query', market, location='site-wide')
        for key in keys:
            row = rows.get(key)
            if row is None:
                continue   # absent row = unknown, not zero
            for field in ('impressions', 'clicks', 'ctr', 'position'):
                evidence[key].metrics['gsc_' + field] = Metric(row.get(field), prov)
