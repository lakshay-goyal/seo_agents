"""LoadPageBriefsNode ('load'): outer graph step 1, exploration JSON -> one PageBrief per page, own domain, data
providers.

The injected PageBriefSelector picks at most SEO_KEYWORD_MAX_PAGES pages. The output folder defaults to <seo_reports>/keywords.
Before anything asks for the judge, LoadPageBriefsNode tells the components where the Jev judge logs its payloads
(components.set_judge_evidence_dir(out_dir)): the default judge is built lazily on first use, and jev_mode() below is
that first use. No configured provider is not an error: the run is DEGRADED and keywords that need data go to REVIEW.
"""

from __future__ import annotations

from seo_agents.keyword_research.keyword_text_normalization import host_without_www_or_none
from seo_agents.shared.errors.error_reporting import labelled_error
from seo_agents.shared.workflow_support.step_logger import done, log, start
from seo_agents.utils.config import setting_int


class LoadPageBriefsNode:
    """Node: exploration JSON -> PageBrief per selectable page (SEO_KEYWORD_MAX_PAGES), own domain, providers."""

    def __init__(self, page_brief_selector, components):
        """page_brief_selector: the PageBriefSelector that turns the exploration JSON into page briefs;
        components: KeywordResearchComponents, gives the toolkit, jev_mode() and set_judge_evidence_dir()."""
        self.page_brief_selector = page_brief_selector
        self.components = components

    def __call__(self, state):
        begun = start('keyword research: load exploration JSON')
        limit = setting_int('SEO_KEYWORD_MAX_PAGES', empty_means_default=True)
        reports, origin, pages, packet = self.page_brief_selector.select(state['reports_dir'],
                                                                         only=state.get('only_pages'), limit=limit,
                                                                         site_url=state.get('site_url'))
        out_dir = state.get('out_dir') or str(reports.root / 'keywords')
        self.components.set_judge_evidence_dir(out_dir)   # the Jev judge logs its payloads under <out_dir>/jev/
        warnings = []
        try:
            providers = list(self.components.toolkit.available_providers() or [])
        except Exception as error:  # noqa: BLE001
            providers = []
            warnings.append(labelled_error('provider discovery failed', error))
        if not providers:
            banner = ('DEGRADED: no keyword data provider configured (DataForSEO / Google Ads / Search Console). Metrics are '
                      'unknown; keywords that need data are sent to REVIEW.')
            warnings.append(banner)
            log('!' * 20 + ' ' + banner + ' ' + '!' * 20)
        log(f'keyword research: {len(pages)} pages, origin={origin}, providers={providers or "none"}')
        done('keyword research: load exploration JSON', begun)
        return {'pages': pages, 'origin': origin, 'own_domain': host_without_www_or_none(origin), 'site_packet': packet,
                'providers': providers, 'warnings': warnings, 'jev_mode': self.components.jev_mode(),
                'out_dir': out_dir}
