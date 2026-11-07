"""Business citations: legitimate business profiles and listings (maps, major platforms) where the business is eligible.

Only for businesses: a local business (exploration found LocalBusiness schema, a postal address or geo signals) gets
the major maps / business-profile platforms; a software product (site type saas) gets the established software
review platforms. Personal sites, publishers and docs get nothing (a citation would not be a real listing).

The list is short and curated (CITATION_PLATFORMS), never a mass-submission list: Google's link-spam policy names
"low-quality directory or bookmark site links". Every item is a MANUAL task that always starts with verification:
is the business eligible, is it listed already, and is the name / address / phone exactly the same as on the site?
Nothing is ever submitted automatically (most of these platforms require the owner to verify by phone, mail or
video, which must not be bypassed).
"""

from __future__ import annotations

from seo_agents.off_page_seo.off_page_domain_models import Evidence, EvidenceKind, OpportunityType
from seo_agents.off_page_seo.opportunity_discovery.base_opportunity_discovery_strategy import BaseOpportunityDiscoveryStrategy

LOCAL_PLATFORMS = (
    ('business.google.com', 'Google Business Profile', 'Maps and local results; owner verification required.'),
    ('bingplaces.com', 'Bing Places for Business', 'Bing Maps listing; can import a verified Google profile.'),
    ('businessconnect.apple.com', 'Apple Business Connect', 'Apple Maps place card; owner verification required.'),
    ('yelp.com', 'Yelp for Business', 'Review platform used by many local searchers (availability varies by country).'),
)
SAAS_PLATFORMS = (
    ('g2.com', 'G2', 'Software reviews from verified users; listing is free, reviews must be genuine.'),
    ('capterra.com', 'Capterra', 'Software directory with user reviews (Gartner Digital Markets).'),
)


class BusinessCitationStrategy(BaseOpportunityDiscoveryStrategy):
    name = 'business_citation'
    opportunity_type = OpportunityType.BUSINESS_CITATION

    def discover(self, profile, competitors, context):
        if profile.local_business.get('applicable'):
            platforms, reason = LOCAL_PLATFORMS, 'local business signals found: ' + ', '.join(profile.local_business['found_signals'])
        elif profile.site_type == 'saas':
            platforms, reason = SAAS_PLATFORMS, 'site type is saas (keyword business profile)'
        else:
            context.extras['business_citations'] = ('not applicable: no local business signals and not a software '
                                                    'product (site type ' + str(profile.site_type) + ')')
            return []
        opportunities = []
        for domain, platform, note in platforms:
            opportunities.append(self.new_opportunity(
                prospect_domain=domain, prospect_url='https://' + domain + '/', title=platform, context=context,
                rationale=f'{platform}: {note} Applicable because {reason}.',
                evidence=[Evidence('curated_citation_platforms', EvidenceKind.CURATED_REFERENCE,
                                   f'{platform} is a major, legitimate business listing platform', url='https://' + domain + '/')],
                details={'manual_task': True, 'verify_first': ['eligibility (physical location / real product)',
                                                               'existing listing (search the platform first)',
                                                               'name, address, phone identical to the website'],
                         'reference_text': ' '.join([profile.brand or '', profile.offering or ''])}))
        return opportunities
