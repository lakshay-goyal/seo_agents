"""Guest contributions: reputable publications on the client's topic that publish expert contributions.

How it works:
    1. Web search for '<topic> "write for us"' and '<topic> "contributor guidelines"'.
    2. Fetch each page and keep it only when the visible text really contains contribution guidelines.
    3. Record the facts the risk rules need: link-selling phrases ("sponsored post price", "link insertion"),
       acceptance of unrelated niches (casino, CBD, essays ...), commercial anchors in its outbound links.

What this is NOT: a link-placement shop. Google's link-spam policy names "guest posting campaigns with keyword-rich
anchor text links" and paid guest posts without rel="sponsored". The opportunity is to contribute one genuinely
useful article where the editor decides on any attribution link (usually an author bio link), so the outreach
pitches an expert topic, never "a dofollow link".
"""

from __future__ import annotations

from seo_agents.off_page_seo.off_page_domain_models import OpportunityType
from seo_agents.off_page_seo.opportunity_discovery.base_opportunity_discovery_strategy import BaseOpportunityDiscoveryStrategy
from seo_agents.off_page_seo.publisher_inspection.publisher_page_signals import publisher_page_signals

QUERY_TEMPLATES = ('{topic} "write for us"', '{topic} "contributor guidelines"')


class GuestContributionStrategy(BaseOpportunityDiscoveryStrategy):
    name = 'guest_contribution'
    opportunity_type = OpportunityType.GUEST_CONTRIBUTION

    def discover(self, profile, competitors, context):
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
                if not signals['contribution_guidelines']:
                    continue
                domains.add(domain)
                opportunity = self.new_opportunity(
                    prospect_url=page.final_url or url, title=document.title, context=context,
                    rationale=('The publication states it accepts contributions ("'
                               + signals['contribution_guidelines'][0] + '"); an original expert article on a topic its '
                               'readers need could earn an editorially given author attribution.'),
                    evidence=[self.page_observation_evidence(page, 'contribution guidelines found: '
                                                             + '; '.join(signals['contribution_guidelines'][:3]))],
                    details={'search_query': result.get('query'), 'guidelines_url': page.final_url or url,
                             'reference_text': ' '.join([document.title or ''] + document.headings[:8])})
                opportunity.page_text = document.text[:4000]
                opportunity.page_signals = signals
                opportunities.append(opportunity)
                if len(opportunities) >= context.settings.max_prospects_per_strategy:
                    return opportunities
        return opportunities
