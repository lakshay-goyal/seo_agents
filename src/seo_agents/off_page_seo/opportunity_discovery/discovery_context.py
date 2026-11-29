"""DiscoveryContext: the shared, budgeted toolbox every discovery strategy uses during one run.

    search(query)              web search with the per-run query budget; failures recorded, never raised
    fetch_document(url)        fetch + parse one public page once per run (budgeted, robots-aware, cached per run)
    link_status(url)           HEAD/GET status of one outbound link (budgeted)
    mark_unavailable(source, reason)   record that a data source could not be used (shown in the report)
    discovery_report()         searches, unavailable sources, errors and budgets used (discovery.json)

Budgets come from OffPageSettings, so a run makes a bounded number of polite requests. Every result is stamped with
its retrieval time so findings keep their provenance.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from seo_agents.off_page_seo.off_page_seo_settings import OffPageSettings
from seo_agents.off_page_seo.publisher_inspection.html_document_parser import parse_html_document
from seo_agents.shared.errors.error_reporting import describe_error
from seo_agents.shared.workflow_support.utc_timestamp import utc_now_iso_with_z_suffix


@dataclass
class DiscoveryContext:
    page_client: object                    # PublicWebPageClient-like: fetch(url) / link_status(url)
    web_search: object | None = None       # search(query, limit) -> [{'url', 'domain', 'title', 'position'}]
    backlinks: object | None = None        # DataForSeoBacklinksClient-like (may be unavailable)
    settings: OffPageSettings = field(default_factory=OffPageSettings)
    now: callable = utc_now_iso_with_z_suffix
    queries_used: int = 0
    fetches_used: int = 0
    link_checks_used: int = 0
    unavailable: dict = field(default_factory=dict)     # source -> reason
    errors: list = field(default_factory=list)
    documents: dict = field(default_factory=dict)       # url -> (FetchedPage, ParsedDocument | None)
    search_log: list = field(default_factory=list)      # [{'query', 'results', 'retrieved_at', 'error'}]
    existing_links_observed: list = field(default_factory=list)   # pages that already link to the client site
    extras: dict = field(default_factory=dict)          # strategy outputs for the report (linkable assets, ...)

    def mark_unavailable(self, source, reason):
        self.unavailable.setdefault(source, reason)

    @property
    def search_available(self):
        return self.web_search is not None and getattr(self.web_search, 'available', True)

    def search(self, query):
        if not self.search_available:
            self.mark_unavailable('web_search', 'no web search configured (SEO_OFFPAGE_SEARCH=0 or no provider)')
            return []
        if self.queries_used >= self.settings.max_search_queries:
            self.mark_unavailable('web_search_budget', f'search budget of {self.settings.max_search_queries} queries used up')
            return []
        self.queries_used += 1
        retrieved_at = self.now()
        try:
            results = list(self.web_search.search(query, limit=self.settings.max_results_per_query) or [])
        except Exception as error:  # noqa: BLE001 - one failing query must not stop discovery
            message = describe_error(error, 160)
            self.errors.append('web search "' + query + '": ' + message)
            self.search_log.append({'query': query, 'results': 0, 'retrieved_at': retrieved_at, 'error': message})
            return []
        self.search_log.append({'query': query, 'results': len(results), 'retrieved_at': retrieved_at, 'error': None})
        return [{**r, 'retrieved_at': retrieved_at, 'query': query} for r in results]

    def fetch_document(self, url):
        """(FetchedPage, ParsedDocument | None). A page is fetched at most once per run."""
        if url in self.documents:
            return self.documents[url]
        if self.fetches_used >= self.settings.max_page_fetches:
            self.mark_unavailable('page_fetch_budget', f'page fetch budget of {self.settings.max_page_fetches} pages used up')
            from seo_agents.external_service_clients.off_page_data_apis.public_web_page_client import FetchedPage
            return FetchedPage(url=url, error='page fetch budget used up'), None
        self.fetches_used += 1
        page = self.page_client.fetch(url)
        document = parse_html_document(page.html, page.final_url or url) if page.ok else None
        self.documents[url] = (page, document)
        return page, document

    def link_status(self, url):
        if self.link_checks_used >= self.settings.max_outbound_link_checks:
            self.mark_unavailable('link_check_budget', 'outbound link check budget used up')
            return {'url': url, 'status': None, 'error': 'link check budget used up'}
        self.link_checks_used += 1
        return self.page_client.link_status(url)

    def discovery_report(self):
        """What this run searched, could not use and spent: the 'discovery' section of seo_reports/offpage/."""
        return {'searches': self.search_log, 'unavailable': self.unavailable, 'errors': self.errors,
                'existing_links_observed': self.existing_links_observed, 'extras': self.extras,
                'budgets_used': {'search_queries': self.queries_used, 'page_fetches': self.fetches_used,
                                 'link_checks': self.link_checks_used}}
