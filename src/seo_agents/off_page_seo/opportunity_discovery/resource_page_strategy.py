"""Resource pages: curated lists of useful links about the client's topic ("resources", "useful links", "reading list").

How it works:
    1. Web search for '<topic> resources', '<topic> "useful links"' for the site's main topics.
    2. Fetch each result once (robots-aware) and keep pages that LOOK curated: a resource-like title or heading and
       at least five outbound links to other sites (publisher_page_signals.resource_page_like).
    3. Skip pages that already link to the client (they are recorded as existing links, not opportunities) and
       link directories ("submit your site"): those are low-quality directory links in Google's link-spam policy.

The curator decides. The opportunity is only worth pursuing when the client has a page that is genuinely as useful
as the links already listed; the matcher checks that against the page's title and headings.
The fetched resource pages without spam footprints are also the input of the keyless broken-link check
(broken_link_building_strategy.py).
"""

from __future__ import annotations

from seo_agents.off_page_seo.off_page_domain_models import OpportunityType
from seo_agents.off_page_seo.opportunity_discovery.base_opportunity_discovery_strategy import BaseOpportunityDiscoveryStrategy
from seo_agents.off_page_seo.publisher_inspection.publisher_page_signals import publisher_page_signals

QUERY_TEMPLATES = ('{topic} resources', '{topic} "useful links"')


def has_spam_footprint(signals):
    return bool(signals['link_selling_phrases'] or signals['spam_vocabulary'] or signals['hidden_external_links']
                or signals['commercial_anchor_share'] >= 0.3)


class ResourcePageStrategy(BaseOpportunityDiscoveryStrategy):
    name = 'resource_page'
    opportunity_type = OpportunityType.RESOURCE_PAGE

    def discover(self, profile, competitors, context):
        opportunities, resource_pages = [], []
        seen = set()
        for query in self.topic_queries(profile, QUERY_TEMPLATES, limit=2):
            for result in context.search(query):
                url, domain = result.get('url'), result.get('domain')
                if not url or url in seen or self.is_own_or_known(domain, profile):
                    continue
                seen.add(url)
                page, document = context.fetch_document(url)
                if document is None:
                    continue
                signals = publisher_page_signals(document, page.final_url or url, profile.domain)
                if not signals['resource_page_like'] or signals['directory_like']:
                    continue
                if not has_spam_footprint(signals):
                    resource_pages.append(url)   # only clean pages are worth a broken-link scan
                if signals['links_to_own_domain']:
                    context.existing_links_observed.append({'page_url': url, 'source': self.name, 'checked_at': page.fetched_at})
                    continue
                opportunity = self.new_opportunity(
                    prospect_url=page.final_url or url, title=document.title, context=context,
                    rationale=(f'Curated resource page about "{result.get("query")}" listing '
                               f'{signals["external_link_count"]} outside resources; a genuinely useful client page '
                               'on the same subject could be suggested to the curator.'),
                    evidence=[self.page_observation_evidence(page, f'resource-style page with {signals["external_link_count"]} '
                                                                   'external links', {'query': result.get('query')})],
                    details={'search_query': result.get('query'),
                             'reference_text': ' '.join([document.title or ''] + document.headings[:6])})
                opportunity.page_text = document.text[:4000]
                opportunity.page_signals = signals
                opportunities.append(opportunity)
                if len(opportunities) >= context.settings.max_prospects_per_strategy:
                    break
        context.extras['resource_pages'] = resource_pages
        return opportunities
