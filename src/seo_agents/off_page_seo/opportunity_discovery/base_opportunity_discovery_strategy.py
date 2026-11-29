"""BaseOpportunityDiscoveryStrategy: the interface every discovery strategy implements (Strategy pattern).

    name                 key in reports and in OpportunityDiscoveryStrategyFactory
    opportunity_type     the OpportunityType every opportunity of this strategy has
    discover(profile, competitors, context) -> [Opportunity]

A strategy only FINDS candidates and records evidence. It never scores, never decides and never contacts anyone:
evaluation, matching and outreach are separate nodes, so every strategy is judged by the same rules.

Shared helpers:
    topic_queries(profile, templates, limit)   search queries built from the site's seed topics / primary keywords
    page_observation_evidence(page, statement) Evidence for something seen on a fetched page (URL + fetch time)
"""

from __future__ import annotations

from seo_agents.off_page_seo.off_page_domain_models import Evidence, EvidenceKind, Opportunity
from seo_agents.shared.workflow_support.url_host_names import url_netloc_without_www


class BaseOpportunityDiscoveryStrategy:
    name = ''
    opportunity_type = None

    def discover(self, profile, competitors, context):
        raise NotImplementedError

    # ---------------------------------------------------------------- helpers for subclasses
    @staticmethod
    def topics(profile, limit=3):
        """The site's topics: business seed topics first, then page primary keywords, then page titles."""
        found = list(profile.seed_topics) + [p.primary_keyword for p in profile.pages if p.primary_keyword]
        if not found:
            found = [p.title for p in profile.pages if p.title]
        unique = list(dict.fromkeys(t.strip() for t in found if t and t.strip()))
        return unique[:limit]

    def topic_queries(self, profile, templates, limit=2):
        return [template.format(topic=topic) for topic in self.topics(profile, limit) for template in templates]

    def new_opportunity(self, *, prospect_url=None, prospect_domain=None, title=None, rationale='', evidence=(), source='',
                        details=None, context=None):
        domain = prospect_domain or url_netloc_without_www(prospect_url or '')
        return Opportunity(type=self.opportunity_type, prospect_domain=domain, prospect_url=prospect_url, title=title,
                           rationale=rationale, evidence=list(evidence), sources=[source or self.name],
                           discovered_at=context.now() if context else None, details=dict(details or {}))

    @staticmethod
    def page_observation_evidence(page, statement, data=None):
        return Evidence('page_fetch', EvidenceKind.OBSERVED, statement, url=page.final_url or page.url,
                        retrieved_at=page.fetched_at, data=dict(data or {}))

    @staticmethod
    def is_own_or_known(domain, profile):
        own = profile.domain
        social_hosts = {url_netloc_without_www(u) for u in profile.social_profiles}
        return not domain or domain == own or (own and domain.endswith('.' + own)) or domain in social_hosts
