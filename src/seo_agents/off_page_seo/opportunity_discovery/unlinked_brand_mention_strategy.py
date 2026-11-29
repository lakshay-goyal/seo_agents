"""Unlinked brand mentions: public pages that name the client's brand but do not link to the client site.

How it works:
    1. Web search for the brand in quotes, excluding the client's own domain ('"Brand" -site:example.com').
    2. Fetch each result (robots-aware) and confirm in the VISIBLE text that the brand is really mentioned
       (whole-word, case-insensitive). Search snippets are never trusted on their own.
    3. If the page already links to the client domain it is an existing backlink (recorded, not an opportunity).
    4. Ambiguous brands: a short single-word brand ("Atlas", "Nova") may name something else. Such a mention counts
       only when the page also mentions the client's domain or one of its topics; otherwise it is kept with
       `ambiguous_brand: true` and goes to additional verification.

Why it works: the author already chose to mention the brand, so asking for attribution is a small, relevant request.
Profiles the client controls (its own social accounts) and profile platforms (LinkedIn, GitHub, Google Scholar,
...) are not outreach targets: they are listed in discovery.json `extras.profile_mentions` to update by hand.
"""

from __future__ import annotations

import re

from seo_agents.off_page_seo.off_page_domain_models import OpportunityType
from seo_agents.off_page_seo.opportunity_discovery.base_opportunity_discovery_strategy import BaseOpportunityDiscoveryStrategy
from seo_agents.off_page_seo.opportunity_evaluation.topical_relevance import topic_terms
from seo_agents.off_page_seo.publisher_inspection.publisher_page_signals import publisher_page_signals

AMBIGUOUS_BRAND_MAX_LENGTH = 8
# Profile and listing platforms: a mention there is usually a profile the brand edits itself (add the link yourself),
# not a publisher to contact. They are reported in discovery.json `extras.profile_mentions`, not as outreach.
PROFILE_PLATFORM_DOMAINS = ('scholar.google.com', 'linkedin.com', 'github.com', 'x.com', 'twitter.com', 'facebook.com',
                            'instagram.com', 'youtube.com', 'medium.com', 'dev.to', 'crunchbase.com', 'about.me',
                            'stackoverflow.com', 'researchgate.net', 'orcid.org', 'behance.net', 'dribbble.com')


def is_profile_platform(domain):
    return any(domain == p or domain.endswith('.' + p) for p in PROFILE_PLATFORM_DOMAINS)


def brand_pattern(brand):
    return re.compile(r'(?<![\w-])' + re.escape(brand) + r'(?![\w-])', re.I)


class UnlinkedBrandMentionStrategy(BaseOpportunityDiscoveryStrategy):
    name = 'unlinked_brand_mention'
    opportunity_type = OpportunityType.UNLINKED_BRAND_MENTION

    def discover(self, profile, competitors, context):
        if not profile.brand:
            context.mark_unavailable(self.name, 'brand name unknown (no keyword business profile and no brand in the '
                                                'exploration reports)')
            return []
        brand = profile.brand
        query = f'"{brand}"' + (f' -site:{profile.domain}' if profile.domain else '')
        ambiguous = len(brand.split()) == 1 and len(brand) <= AMBIGUOUS_BRAND_MAX_LENGTH
        topic_words = {t for t in topic_terms(' '.join(self.topics(profile, 5))) if ' ' not in t}
        opportunities = []
        for result in context.search(query):
            url, domain = result.get('url'), result.get('domain')
            if not url or self.is_own_or_known(domain, profile):
                continue
            if is_profile_platform(domain):
                context.extras.setdefault('profile_mentions', []).append(
                    {'url': url, 'note': 'profile / listing platform: if it is your own profile, add the link yourself'})
                continue
            page, document = context.fetch_document(url)
            if document is None:
                continue
            match = brand_pattern(brand).search(document.text)
            if not match:
                continue   # the search engine matched something else (snippet, URL); not a visible mention
            signals = publisher_page_signals(document, page.final_url or url, profile.domain)
            if signals['links_to_own_domain']:
                context.existing_links_observed.append({'page_url': page.final_url or url, 'source': self.name,
                                                        'checked_at': page.fetched_at})
                continue
            start = max(0, match.start() - 160)
            mention = document.text[start:match.end() + 160].strip()
            page_words = set(topic_terms(document.text[:6000]))
            confirmed_context = (profile.domain and profile.domain in document.text.lower()) or bool(topic_words & page_words)
            opportunity = self.new_opportunity(
                prospect_url=page.final_url or url, title=document.title, context=context,
                rationale=(f'The page mentions "{brand}" without linking to {profile.domain or "the site"}; a link '
                           'would let its readers find the source the author already refers to.'),
                evidence=[self.page_observation_evidence(page, f'visible text mentions "{brand}"', {'mention': mention})],
                details={'mention_text': mention, 'ambiguous_brand': bool(ambiguous and not confirmed_context),
                         'reference_text': ' '.join([document.title or '', mention])})
            opportunity.page_text = document.text[:4000]
            opportunity.page_signals = signals
            opportunities.append(opportunity)
            if len(opportunities) >= context.settings.max_prospects_per_strategy:
                break
        return opportunities
