"""KeywordDataAggregator: implements keyword_research_protocols.ResearchToolkit by aggregating every configured provider.

enrich() asks KeywordEnrichmentStrategyFactory for one enrichment strategy per configured metrics provider
(DataForSEO, then Google Ads, then Search Console; keyword_enrichment_strategies.py) and runs them in that order,
then adds the computed trend, the SERP metrics and the content alignment. The other ResearchToolkit methods (SERP,
competitor URLs / keywords, expansions, questions, page queries, trends) stay here.

Rules: a metric a provider did not return is None (unknown) with the provenance of the call that was asked; provider
failures are appended to KeywordEvidence.errors; volumes keep both provenances (search_volume = DataForSEO,
search_volume_ads = Google Ads; search_volume falls back to Ads only when DataForSEO is not configured or returned
nothing). Ads competition is paid competition (ads_competition) and never becomes keyword_difficulty.

Env (besides each provider's credentials): SEO_KEYWORD_ENRICH_SERP ('0' skips the per-keyword SERP call in enrich(),
which then leaves click_opportunity / serp_authority_share unknown).
"""

from __future__ import annotations

from collections import defaultdict

from seo_agents.keyword_research.keyword_domain_models import (KeywordCandidate, KeywordEvidence, KeywordKind, Market,
                                                               Metric, PageBrief, Provenance, SerpResult, SerpSnapshot,
                                                               Source, Tail)
from seo_agents.keyword_research.keyword_data_collection import derived_keyword_metrics
from seo_agents.keyword_research.keyword_data_collection.keyword_enrichment_strategy_factory import KeywordEnrichmentStrategyFactory
from seo_agents.keyword_research.keyword_data_collection.provider_response_readers import (labs_intent,
                                                                                           provider_provenance,
                                                                                           record_provider_failure,
                                                                                           volume_kd_note)
from seo_agents.keyword_research.keyword_text_normalization import normalize
from seo_agents.external_service_clients.keyword_data_apis.dataforseo_client import (
    EP_RANKED, EP_RELATED, EP_SERP, EP_SUGGESTIONS, DataForSEOClient,
)
from seo_agents.external_service_clients.keyword_data_apis.google_ads_keyword_planner_client import GoogleAdsKeywordPlannerClient
from seo_agents.external_service_clients.keyword_data_apis.cached_http_transport import HttpTransport, ProviderError
from seo_agents.external_service_clients.keyword_data_apis.provider_env_settings import provider_env_flag
from seo_agents.external_service_clients.keyword_data_apis.google_autocomplete_questions_client import GoogleAutocompleteQuestionsClient, is_question
from seo_agents.external_service_clients.keyword_data_apis.google_search_console_client import GoogleSearchConsoleClient
from seo_agents.external_service_clients.keyword_data_apis.google_trends_client import BATCH as TRENDS_BATCH, GoogleTrendsClient
from seo_agents.keyword_research.keyword_data_collection.keyword_data_provider_factory import KeywordDataProviderFactory
from seo_agents.shared.workflow_support.step_logger import log


def tail_of(keyword: str) -> Tail:
    return Tail.LONG if len(keyword.split()) >= 3 else Tail.SHORT


class KeywordDataAggregator:
    """Tool: one ResearchToolkit over every available provider client (enrich, expand, questions, SERP, trends, GSC)."""

    def __init__(self, *, dataforseo: DataForSEOClient | None = None, google_ads: GoogleAdsKeywordPlannerClient | None = None,
                 search_console: GoogleSearchConsoleClient | None = None, autocomplete: GoogleAutocompleteQuestionsClient | None = None,
                 trends: GoogleTrendsClient | None = None, enrich_serp: bool = True, log_skipped: bool = True,
                 enrichment_strategy_factory: KeywordEnrichmentStrategyFactory | None = None):
        self.dataforseo = dataforseo if dataforseo and dataforseo.available else None
        self.google_ads = google_ads if google_ads and google_ads.available else None
        self.search_console = search_console if search_console and search_console.available else None
        self.autocomplete = autocomplete if autocomplete and autocomplete.available else None
        if trends is None and self.dataforseo:
            trends = GoogleTrendsClient(self.dataforseo)
        self.trends = trends if trends and trends.available else None
        self.enrich_serp = enrich_serp
        self.enrichment_strategy_factory = enrichment_strategy_factory or KeywordEnrichmentStrategyFactory()
        self._serp_cache: dict[tuple, SerpSnapshot | None] = {}
        if log_skipped:
            self._log_skipped()

    @classmethod
    def from_env(cls, transport: HttpTransport | None = None):
        """Every provider client built from env by KeywordDataProviderFactory (missing credentials = skipped)."""
        providers = KeywordDataProviderFactory(transport).create_all_from_env()
        return cls(**providers, enrich_serp=provider_env_flag('SEO_KEYWORD_ENRICH_SERP', True))

    def _log_skipped(self):
        notes = {
            'dataforseo': (self.dataforseo, 'DATAFORSEO_LOGIN / DATAFORSEO_PASSWORD not set'),
            'google_ads': (self.google_ads, 'GOOGLE_ADS_* credentials not set'),
            'gsc': (self.search_console, 'GSC_CLIENT_ID / GSC_CLIENT_SECRET / GSC_REFRESH_TOKEN / GSC_SITE_URL not set'),
            'google_trends': (self.trends, 'needs DataForSEO credentials'),
            'autocomplete': (self.autocomplete, 'disabled by SEO_KEYWORD_AUTOCOMPLETE=0'),
        }
        for name, (provider, why) in notes.items():
            if provider is None:
                log('keyword providers: ' + name + ' skipped (' + why + ')')
        log('keyword providers: active = ' + (', '.join(self.available_providers()) or 'none'))

    def available_providers(self) -> list[str]:
        pairs = [('dataforseo', self.dataforseo), ('google_ads', self.google_ads), ('gsc', self.search_console),
                 ('google_trends', self.trends), ('autocomplete', self.autocomplete)]
        return [name for name, provider in pairs if provider is not None]

    # ------------------------------------------------------------ enrich
    def enrich(self, keywords: list[str], market: Market, *, page: PageBrief | None = None) -> dict[str, KeywordEvidence]:
        keys = list(dict.fromkeys(normalize(k) for k in keywords if normalize(k)))
        evidence = {k: KeywordEvidence(keyword=k) for k in keys}
        if not keys:
            return evidence
        clients = {'dataforseo': self.dataforseo, 'google_ads': self.google_ads, 'search_console': self.search_console}
        for strategy in self.enrichment_strategy_factory.create_all_in_run_order(clients):
            strategy.enrich(keys, market, evidence)
        for key, ev in evidence.items():
            self._computed_trend(ev, market)
            if self.dataforseo and self.enrich_serp:
                self._enrich_serp(key, ev, market, page, evidence)
            if page is not None:
                ev.metrics['content_alignment'] = Metric(
                    derived_keyword_metrics.content_alignment(key, page), provider_provenance('computed', 'metrics_compute.content_alignment', market))
        return evidence

    def _enrich_serp(self, key, ev, market, page, evidence):
        try:
            snapshot = self.serp(key, market, raise_errors=True)
        except ProviderError as error:
            record_provider_failure(evidence, [key], 'dataforseo', error)
            return
        if snapshot is None:
            return
        ev.serp = snapshot
        computed = provider_provenance('computed', 'metrics_compute.serp', market)
        ev.metrics['click_opportunity'] = Metric(derived_keyword_metrics.click_opportunity(snapshot.features), computed)
        ev.metrics['serp_authority_share'] = Metric(derived_keyword_metrics.serp_authority_share(snapshot.results), computed)
        ev.competitor_urls = [r.url for r in snapshot.results if r.result_type == 'organic'
                              and not derived_keyword_metrics.is_high_authority(r.domain) and not derived_keyword_metrics.is_aggregator(r.domain)
                              and not (page and page.absolute_url
                                       and derived_keyword_metrics.matches_domain(r.domain, [derived_keyword_metrics.host_without_www_or_empty(page.absolute_url)]))][:5]

    def _computed_trend(self, ev: KeywordEvidence, market):
        monthly = ev.value('monthly_searches')
        if not monthly:
            return
        direction, peaks = derived_keyword_metrics.trend_analysis(monthly)
        prov = provider_provenance('computed', 'metrics_compute.trend_analysis', market)
        ev.metrics['trend_direction'] = Metric(direction, prov)
        ev.metrics['seasonal_peak_months'] = Metric(peaks if direction == 'seasonal' else None, prov)

    # ------------------------------------------------------------ SERP
    def serp(self, keyword: str, market: Market, *, raise_errors: bool = False) -> SerpSnapshot | None:
        if not self.dataforseo:
            return None
        key = (normalize(keyword), market.location_code, market.language_code)
        if key in self._serp_cache:
            return self._serp_cache[key]
        try:
            raw = self.dataforseo.serp(key[0], market)
        except ProviderError as error:
            if raise_errors:
                raise
            log('keyword providers: dataforseo serp: ' + str(error))
            return None
        snapshot = parse_serp(key[0], raw, provider_provenance('dataforseo', EP_SERP, market)) if raw else None
        self._serp_cache[key] = snapshot
        return snapshot

    def competitor_urls(self, keywords: list[str], market: Market, *, own_domain: str | None,
                        limit: int = 5) -> list[str]:
        own = derived_keyword_metrics.host_without_www_or_empty(own_domain) if own_domain else None
        counts, positions = defaultdict(int), defaultdict(list)
        for keyword in keywords:
            snapshot = self.serp(keyword, market)
            for r in (snapshot.results if snapshot else []):
                if r.result_type != 'organic' or not r.url:
                    continue
                if (own and derived_keyword_metrics.matches_domain(r.domain, [own])) or derived_keyword_metrics.is_high_authority(r.domain) \
                        or derived_keyword_metrics.is_aggregator(r.domain):
                    continue
                counts[r.url] += 1
                positions[r.url].append(r.position)
        ranked = sorted(counts, key=lambda u: (-counts[u], sum(positions[u]) / len(positions[u]), u))
        return ranked[:limit]

    # ------------------------------------------------------------ candidate sources
    def expand(self, seeds: list[str], market: Market, *, limit: int = 50) -> list[KeywordCandidate]:
        seeds = [normalize(s) for s in seeds if normalize(s)]
        seen = set(seeds)
        out: list[KeywordCandidate] = []
        if not seeds:
            return out
        per_seed = max(5, limit // max(1, len(seeds)))

        def add(text, source, intent, rationale):
            text = normalize(text)
            if text and text not in seen and len(out) < limit:
                seen.add(text)
                out.append(KeywordCandidate(keyword=text, page_id='', kind=KeywordKind.SECONDARY, source=source,
                                            tail=tail_of(text), hypothesized_intent=intent, rationale=rationale))

        if self.dataforseo:
            for seed in seeds:
                for endpoint, call in ((EP_SUGGESTIONS, self.dataforseo.keyword_suggestions),
                                       (EP_RELATED, self.dataforseo.related_keywords)):
                    try:
                        items = call(seed, market, limit=per_seed)
                    except ProviderError as error:
                        log('keyword providers: dataforseo expand: ' + str(error))
                        continue
                    for item in items:
                        add(item.get('keyword'), Source.RELATED_EXPANSION, labs_intent(item),
                            'dataforseo ' + endpoint.split('/')[-2] + ' of "' + seed + '" ' + volume_kd_note(item))
        if self.google_ads:
            try:
                for text, metrics in self.google_ads.keyword_ideas(seeds, market, limit=limit):
                    add(text, Source.ADS_IDEAS, None, 'google ads keyword ideas (avg monthly searches '
                        + str(metrics.get('search_volume')) + ', paid competition '
                        + str(metrics.get('ads_competition_level')) + ')')
            except ProviderError as error:
                log('keyword providers: google_ads ideas: ' + str(error))
        return out

    def questions(self, seeds: list[str], market: Market, *, limit: int = 30) -> list[KeywordCandidate]:
        seeds = [normalize(s) for s in seeds if normalize(s)]
        seen = set(seeds)
        out: list[KeywordCandidate] = []

        def add(text, rationale):
            text = normalize(text).rstrip('?').strip()
            if text and text not in seen:
                seen.add(text)
                kind = KeywordKind.QUESTION if is_question(text) else KeywordKind.SECONDARY
                out.append(KeywordCandidate(keyword=text, page_id='', kind=kind, source=Source.QUESTION_EXPANSION,
                                            tail=tail_of(text), rationale=rationale))

        for seed in seeds:   # People-Also-Ask first: real questions Google shows for the seed
            snapshot = self.serp(seed, market) if self.dataforseo else None
            for question in (snapshot.people_also_ask if snapshot else []):
                add(question, 'people also ask for "' + seed + '"')
        if self.autocomplete:
            per_seed = max(5, limit // max(1, len(seeds)))
            for seed in seeds:
                try:
                    for suggestion in self.autocomplete.expand(seed, market, limit=per_seed):
                        add(suggestion, 'google autocomplete for "' + seed + '"')
                except ProviderError as error:
                    log('keyword providers: autocomplete: ' + str(error))
        out.sort(key=lambda c: c.kind != KeywordKind.QUESTION)
        return out[:limit]

    def competitor_keywords(self, url: str, market: Market, *, limit: int = 100) -> list[KeywordCandidate]:
        if not self.dataforseo:
            return []
        try:
            rows = self.dataforseo.ranked_keywords(url, market, limit=limit)
        except ProviderError as error:
            log('keyword providers: dataforseo ranked_keywords: ' + str(error))
            return []
        out, seen = [], set()
        for item, serp_item in rows:
            text = normalize(item.get('keyword'))
            if not text or text in seen:
                continue
            seen.add(text)
            out.append(KeywordCandidate(
                keyword=text, page_id='', kind=KeywordKind.SECONDARY, source=Source.COMPETITOR_REVERSE,
                tail=tail_of(text), hypothesized_intent=labs_intent(item),
                rationale='competitor page ranks #' + str(serp_item.get('rank_group')) + ' '
                          + volume_kd_note(item) + ' via ' + EP_RANKED,
                competitor_url=url))
        return out[:limit]

    def page_queries(self, page_url: str, market: Market) -> list[KeywordCandidate]:
        if not self.search_console:
            return []
        try:
            rows = self.search_console.page_queries(page_url)
        except ProviderError as error:
            log('keyword providers: gsc: ' + str(error))
            return []
        rows.sort(key=lambda r: -(r.get('impressions') or 0))
        return [KeywordCandidate(keyword=r['query'], page_id='', kind=KeywordKind.SECONDARY, source=Source.GSC,
                                 tail=tail_of(r['query']),
                                 rationale='search console (90d): ' + str(r.get('impressions')) + ' impressions, '
                                           + str(r.get('clicks')) + ' clicks, avg position ' + str(r.get('position')))
                for r in rows]

    def compare_trends(self, keywords: list[str], market: Market) -> dict[str, dict]:
        if not self.trends:
            return {}
        out = {}
        keys = list(dict.fromkeys(normalize(k) for k in keywords if normalize(k)))
        for i in range(0, len(keys), TRENDS_BATCH):
            batch = keys[i:i + TRENDS_BATCH]
            try:
                out.update(self.trends.compare(batch, market))
            except ProviderError as error:
                log('keyword providers: google_trends: ' + str(error))
                for k in batch:
                    out[k] = {'error': 'google_trends: ' + str(error)}
        return out


def parse_serp(keyword: str, raw: dict, provenance: Provenance) -> SerpSnapshot:
    results, paa = [], []
    features = [t for t in (raw.get('item_types') or []) if t != 'organic']
    for item in raw.get('items') or []:
        kind = item.get('type') or 'other'
        if kind not in features and kind != 'organic':
            features.append(kind)
        if kind == 'people_also_ask':
            for element in item.get('items') or []:
                if element.get('title'):
                    paa.append(element['title'].strip())
            continue
        if not item.get('url'):
            continue
        position = item.get('rank_group') if kind == 'organic' else item.get('rank_absolute')
        results.append(SerpResult(position=int(position or 0), url=item['url'],
                                  domain=derived_keyword_metrics.host_without_www_or_empty(item.get('domain') or item['url']), title=item.get('title') or '',
                                  result_type=kind, page_type_guess=derived_keyword_metrics.serp_page_type_guess(item['url'], item.get('title'))))
    return SerpSnapshot(keyword=keyword, results=results, features=features, people_also_ask=paa,
                        provenance=provenance)
