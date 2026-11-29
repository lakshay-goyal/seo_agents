"""Social and community distribution: where a genuinely useful client resource could be shared by a person.

Deterministic and curated: the client's linkable assets (or, without any, its main pages) paired with communities
that fit the site type. Each item is a MANUAL task with the community's self-promotion rule as its first step.

Why this is not a backlink tactic: links in posts and comments are user-generated (rel="ugc" / "nofollow" on almost
every platform) and Google's link-spam policy lists "forum comments with optimized links". The value is audience,
referral visits and discovery by people who might later cite the resource. Nothing is ever posted automatically.
"""

from __future__ import annotations

from seo_agents.off_page_seo.off_page_domain_models import Evidence, EvidenceKind, OpportunityType
from seo_agents.off_page_seo.opportunity_discovery.base_opportunity_discovery_strategy import BaseOpportunityDiscoveryStrategy

COMMUNITIES_BY_SITE_TYPE = {
    'personal': (('linkedin.com', 'LinkedIn', 'share as a post with your own commentary'),
                 ('news.ycombinator.com', 'Hacker News', 'only original, substantive work; "Show HN" rules apply'),
                 ('dev.to', 'DEV Community', 'cross-post with a canonical URL to the original')),
    'saas': (('linkedin.com', 'LinkedIn', 'company page and team members sharing in their own words'),
             ('producthunt.com', 'Product Hunt', 'launch posts for genuinely new products or major features'),
             ('reddit.com', 'Reddit', 'only subreddits whose rules allow it; participate before sharing')),
    'default': (('linkedin.com', 'LinkedIn', 'share as a post with your own commentary'),
                ('reddit.com', 'Reddit', 'only subreddits whose rules allow it; participate before sharing')),
}
SELF_PROMOTION_RULE = 'Read and follow the community rules on self-promotion; share only where the resource answers a real question.'


class CommunityDistributionStrategy(BaseOpportunityDiscoveryStrategy):
    name = 'community_distribution'
    opportunity_type = OpportunityType.COMMUNITY_DISTRIBUTION

    def discover(self, profile, competitors, context):
        assets = [p for p in profile.pages if p.is_linkable_asset] or profile.pages[:1]
        if not assets:
            return []
        communities = COMMUNITIES_BY_SITE_TYPE.get(profile.site_type) or COMMUNITIES_BY_SITE_TYPE['default']
        asset = assets[0]
        opportunities = []
        for domain, platform, note in communities:
            opportunities.append(self.new_opportunity(
                prospect_domain=domain, prospect_url='https://' + domain + '/', title=platform, context=context,
                rationale=(f'Share "{asset.title or asset.url}" on {platform} ({note}). Links there are user-generated '
                           '(ugc/nofollow): the goal is readers and referral visits, not ranking credit.'),
                evidence=[Evidence('curated_communities', EvidenceKind.CURATED_REFERENCE,
                                   f'{platform} fits a {profile.site_type} site', url='https://' + domain + '/')],
                details={'manual_task': True, 'asset_url': asset.url, 'platform_rule': SELF_PROMOTION_RULE,
                         'reference_text': asset.topic_text()}))
        return opportunities
