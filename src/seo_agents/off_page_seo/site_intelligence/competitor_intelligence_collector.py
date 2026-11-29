"""CompetitorIntelligenceCollector: who competes with the client site, and in which sense.

Three different kinds of competitor, kept apart because they answer different questions:

    business_competitor       sells the same thing: named in the keyword business profile or passed with --competitor
    search_competitor         ranks for the same queries: competitor URLs from keyword research, plus the domains in
                              the top results for the client's primary keywords (web search; platforms such as
                              Wikipedia, YouTube or Reddit are not competitors and are skipped)
    link_profile_competitor   shares referring domains with the client (DataForSEO backlinks/competitors, optional)

A domain can be several kinds at once. Each one keeps the evidence (query, rank, source, time) that made it a
competitor. Business competitors always stay in the list; the rest are ranked by how often they appeared.
"""

from __future__ import annotations

from collections import Counter, defaultdict

from seo_agents.off_page_seo.off_page_domain_models import Competitor, CompetitorKind, Evidence, EvidenceKind
from seo_agents.shared.errors.error_reporting import describe_error
from seo_agents.shared.workflow_support.url_host_names import host_without_www, url_netloc_without_www

NON_COMPETITOR_PLATFORM_DOMAINS = ('wikipedia.org', 'youtube.com', 'reddit.com', 'quora.com', 'medium.com', 'linkedin.com',
                                   'github.com', 'amazon.', 'facebook.com', 'x.com', 'twitter.com', 'pinterest.com',
                                   'stackoverflow.com', 'dev.to', 'instagram.com', 'tiktok.com', 'google.com', 'apple.com')
SEARCH_QUERIES_FOR_COMPETITORS = 3


def is_platform(domain):
    return any(domain == p or domain.endswith('.' + p) or (p.endswith('.') and p in domain) for p in NON_COMPETITOR_PLATFORM_DOMAINS)


def bare(domain_or_url):
    text = (domain_or_url or '').strip()
    return url_netloc_without_www(text) if '://' in text else host_without_www(text.split('/', 1)[0])


class CompetitorIntelligenceCollector:
    """Tool: collect(profile, context) -> [Competitor] (business first, then by number of sightings)."""

    def collect(self, profile, context):
        kinds, evidence, sightings = defaultdict(set), defaultdict(list), Counter()
        own = profile.domain
        for name in profile.named_competitors:
            domain = bare(name) if '.' in name else None
            if domain and domain != own:
                kinds[domain].add(CompetitorKind.BUSINESS)
                evidence[domain].append(Evidence('business_profile', EvidenceKind.CLIENT_SITE_FACT,
                                                 'named as a business competitor (keyword business profile or --competitor)'))
                sightings[domain] += 3
        for url in profile.keyword_competitor_urls:
            domain = bare(url)
            if domain and domain != own and not is_platform(domain):
                kinds[domain].add(CompetitorKind.SEARCH)
                evidence[domain].append(Evidence('keyword_research', EvidenceKind.CLIENT_SITE_FACT,
                                                 'ranks for a keyword mapped to the client site', url=url))
                sightings[domain] += 1
        primaries = [p.primary_keyword for p in profile.pages if p.primary_keyword][:SEARCH_QUERIES_FOR_COMPETITORS]
        for keyword in primaries:
            for result in context.search(keyword):
                domain = result.get('domain') or bare(result.get('url'))
                if not domain or domain == own or is_platform(domain):
                    continue
                kinds[domain].add(CompetitorKind.SEARCH)
                evidence[domain].append(Evidence('web_search', EvidenceKind.OBSERVED,
                                                 f'position {result.get("position")} for "{keyword}"', url=result.get('url'),
                                                 retrieved_at=result.get('retrieved_at')))
                sightings[domain] += 1
        if own and context.backlinks is not None and getattr(context.backlinks, 'available', False):
            try:
                for row in context.backlinks.backlink_competitors(own, limit=10):
                    domain = row.get('domain')
                    if not domain or domain == own or is_platform(domain):
                        continue
                    kinds[domain].add(CompetitorKind.LINK_PROFILE)
                    evidence[domain].append(Evidence('dataforseo_backlinks', EvidenceKind.THIRD_PARTY_ESTIMATE,
                                                     f'shares {row.get("intersections")} referring domains with {own}',
                                                     retrieved_at=context.now(), data=row))
                    sightings[domain] += 1
            except Exception as error:  # noqa: BLE001 - optional provider
                context.mark_unavailable('dataforseo_backlinks', describe_error(error, 160))
        elif context.backlinks is not None:
            context.mark_unavailable('dataforseo_backlinks', 'DataForSEO credentials not configured (link-profile '
                                     'competitors and competitor backlink data are unavailable)')
        ranked = sorted(kinds, key=lambda d: (CompetitorKind.BUSINESS not in kinds[d], -sightings[d], d))
        business = [d for d in ranked if CompetitorKind.BUSINESS in kinds[d]]
        others = [d for d in ranked if CompetitorKind.BUSINESS not in kinds[d]][:max(0, context.settings.max_competitors - len(business))]
        return [Competitor(domain=d, kinds=sorted(kinds[d], key=lambda k: k.value), evidence=evidence[d])
                for d in business + others]
