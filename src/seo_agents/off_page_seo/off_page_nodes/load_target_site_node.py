"""LoadTargetSiteNode ('load'): read seo_reports/ into a TargetSiteProfile, open the ledger, set up the budgeted
DiscoveryContext, and record which data sources are available this run."""

from __future__ import annotations

from seo_agents.off_page_seo.opportunity_discovery.discovery_context import DiscoveryContext
from seo_agents.off_page_seo.outreach_ledger.outreach_ledger import OutreachLedger
from seo_agents.shared.workflow_support.step_logger import log


class LoadTargetSiteNode:
    name = 'load'

    def __init__(self, workflow):
        self.workflow = workflow

    def __call__(self, state):
        workflow = self.workflow
        profile = workflow.profile_builder.build(state['reports_dir'], state.get('site_url'), state.get('cli_competitors') or [])
        context = DiscoveryContext(page_client=workflow.page_client, web_search=workflow.web_search,
                                   backlinks=workflow.backlinks, settings=workflow.settings, now=workflow.now)
        ledger = OutreachLedger(state['ledger_path'], now=workflow.now)
        sources = {name: bool(getattr(component, 'available', component is not None)) for name, component in (
            ('web_search', workflow.web_search), ('dataforseo_backlinks', workflow.backlinks), ('hunter', workflow.hunter),
            ('search_console', workflow.search_console), ('ga4', workflow.analytics),
            ('llm_outreach_writer', workflow.llm_outreach_writer))}
        sources['public_page_fetch'] = bool(getattr(workflow.page_client, 'enabled', True))
        log('off-page: client ' + str(profile.domain) + ', ' + str(len(profile.pages)) + ' pages, sources '
            + ', '.join(k for k, v in sources.items() if v))
        return {'profile': profile, 'context': context, 'ledger': ledger, 'data_sources': sources,
                'warnings': list(profile.warnings), 'errors': []}
