"""Digital PR: publications that write data-driven articles on the client's topic, and what the client could offer them.

Two parts:
    1. Linkable-asset inventory (no network): client pages that deserve citations: original data or research,
       tools, templates, in-depth guides (TargetSiteProfile pages with is_linkable_asset). Written to the report.
    2. Publications: web search for '<topic> statistics' / '<topic> study'; keep fetched pages that are editorial
       (an author or a date) and cite data. These writers regularly reference sources like the client's asset.

When the client has NO linkable asset, the opportunity still appears but as "requires new content research" with a
concrete idea (an original data study on the topic): journalists cover new information, not sales pages.

Requests for expert commentary (Qwoted, Featured, Help a B2B Writer and similar) have no public API and need a
person to answer under their own name; they are listed in the report as manual channels, never automated.
"""

from __future__ import annotations

from seo_agents.off_page_seo.off_page_domain_models import OpportunityType
from seo_agents.off_page_seo.opportunity_discovery.base_opportunity_discovery_strategy import BaseOpportunityDiscoveryStrategy
from seo_agents.off_page_seo.publisher_inspection.publisher_page_signals import publisher_page_signals

QUERY_TEMPLATES = ('{topic} statistics', '{topic} study')
EXPERT_COMMENTARY_CHANNELS = (
    {'name': 'Qwoted', 'url': 'https://www.qwoted.com/', 'note': 'journalists request expert sources; answer personally'},
    {'name': 'Featured', 'url': 'https://featured.com/', 'note': 'expert Q&A answers that publishers may quote'},
    {'name': 'Help a B2B Writer', 'url': 'https://helpab2bwriter.com/', 'note': 'B2B writers looking for sources'},
)


class DigitalPrStrategy(BaseOpportunityDiscoveryStrategy):
    name = 'digital_pr'
    opportunity_type = OpportunityType.DIGITAL_PR

    def discover(self, profile, competitors, context):
        assets = [{'url': p.url, 'title': p.title, 'reasons': p.asset_reasons} for p in profile.pages if p.is_linkable_asset]
        context.extras['linkable_assets'] = assets
        context.extras['expert_commentary_channels'] = list(EXPERT_COMMENTARY_CHANNELS)
        opportunities, domains = [], set()
        for query in self.topic_queries(profile, QUERY_TEMPLATES, limit=2):
            for result in context.search(query):
                url, domain = result.get('url'), result.get('domain')
                if not url or domain in domains or self.is_own_or_known(domain, profile):
                    continue
                page, document = context.fetch_document(url)
                if document is None:
                    continue
                signals = publisher_page_signals(document, page.final_url or url, profile.domain)
                editorial = signals['has_author'] or signals['has_publish_date']
                cites_data = signals['original_data_signals'] > 0 or signals['external_link_count'] >= 5
                if not (editorial and cites_data) or signals['resource_page_like']:
                    continue
                domains.add(domain)
                pitch = (f'offer "{assets[0]["title"]}" as a source' if assets else
                         'no citable asset yet: research an original data study on this topic first')
                opportunity = self.new_opportunity(
                    prospect_url=page.final_url or url, title=document.title, context=context,
                    rationale=(f'Editorial article on "{result.get("query")}" that cites outside data; publications like '
                               f'this reference new research and expert sources ({pitch}).'),
                    evidence=[self.page_observation_evidence(page, 'editorial page (author or date) citing data, '
                                                             f'{signals["external_link_count"]} external links')],
                    details={'search_query': result.get('query'), 'has_linkable_asset': bool(assets),
                             'content_idea': None if assets else f'original data study: {result.get("query")}',
                             'reference_text': ' '.join([document.title or ''] + document.headings[:8])})
                opportunity.page_text = document.text[:4000]
                opportunity.page_signals = signals
                opportunities.append(opportunity)
                if len(opportunities) >= context.settings.max_prospects_per_strategy:
                    return opportunities
        return opportunities
