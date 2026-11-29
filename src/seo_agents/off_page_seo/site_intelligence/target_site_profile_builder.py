"""TargetSiteProfileBuilder: what the off-page stage knows about the client site, from seo_reports/ only.

Reads the exploration output and the keyword research output through exploration_report_reader (never client source):

    origin / domain       measured final URL (or --site-url)
    brand + variants      keyword business profile brand, else exploration brand candidates; plus the domain label
    site type, offering, audience, seed topics, market   keyword_map.json `business` / `market` (when step 4 ran)
    pages                 every page: title, headings, keyword plan (primary / secondary / intent), word count, and
                          whether it is a linkable asset (original data, guide, tool, research, long reference)
    social profiles       sameAs / profile links found on the pages
    outbound domains      external domains the site already links to (partner and integration candidates)
    competitors           business-profile competitors and keyword research competitor URLs
    local business        whether exploration found LocalBusiness schema / postal address / geo signals

Missing inputs are recorded in `warnings` (for example "keyword research output missing: no seed topics").
"""

from __future__ import annotations

from collections import Counter
import re

from seo_agents.exploration_report_reader import page_field_accessors
from seo_agents.exploration_report_reader.brand_and_site_type_detection import brand_candidates, profile_urls, site_type_guess
from seo_agents.exploration_report_reader.exploration_report_lookups import measured_site_origin
from seo_agents.exploration_report_reader.exploration_reports_loader import load_reports
from seo_agents.exploration_report_reader.page_link_records import url_hostname_without_www_or_empty
from seo_agents.off_page_seo.off_page_domain_models import TargetPage, TargetSiteProfile
from seo_agents.shared.exploration_contract import exploration_signals

ASSET_TITLE_WORDS = re.compile(r'\b(?:guide|statistics|stats|research|study|report|survey|benchmark|calculator|tool|'
                               r'template|checklist|glossary|dataset|case study|how to|tutorial|cheat sheet|framework)\b', re.I)
ORIGINAL_DATA_WORDS = re.compile(r'\b(?:we surveyed|our survey|our study|we analy[sz]ed|original research|our data|'
                                 r'dataset|benchmark|we found)\b', re.I)
LONG_REFERENCE_WORDS = 1500
LOCAL_SIGNAL_IDS = ('local-schema', 'postal-address', 'geo')


def linkable_asset_reasons(title, headings, copy, word_count):
    reasons = []
    if ASSET_TITLE_WORDS.search(' '.join([title or ''] + headings[:5])):
        reasons.append('title/headings describe a reference resource (guide, research, tool, template, ...)')
    if ORIGINAL_DATA_WORDS.search(' '.join(copy)):
        reasons.append('copy mentions original data or research')
    if word_count >= LONG_REFERENCE_WORDS:
        reasons.append(f'long reference page ({word_count} words)')
    return reasons


class TargetSiteProfileBuilder:
    """Tool: build(reports_dir, site_url=None, extra_competitors=()) -> TargetSiteProfile."""

    def __init__(self, reports_loader=load_reports):
        self.reports_loader = reports_loader

    def build(self, reports_dir, site_url=None, extra_competitors=()):
        reports = self.reports_loader(reports_dir)
        warnings = []
        keyword_map = reports.keyword_map or {}
        business = keyword_map.get('business') or {}
        market = keyword_map.get('market') or {}
        if not keyword_map:
            warnings.append('keyword research output (seo_reports/keywords/keyword_map.json) missing: no business '
                            'profile, seed topics or keyword competitors; topical relevance uses page titles only')
        origin = measured_site_origin(reports, site_url)
        if not origin:
            warnings.append('site origin unknown (no measured URL and no --site-url): own-domain checks are limited')
        domain = url_hostname_without_www_or_empty(origin) if origin else None
        candidates = brand_candidates(reports)
        brand = business.get('brand') or (candidates[0] if candidates else None)
        if not brand:
            warnings.append('brand name unknown: unlinked brand mention discovery is skipped')
        plans = keyword_map.get('pages') or {}
        pages, all_links = [], []
        for row in reports.page_rows():
            page = reports.pages.get(row['id']) or {}
            title = page_field_accessors.page_title(page) or row.get('title')
            headings = [h['text'] for h in page_field_accessors.heading_texts(page)][:12]
            copy = page_field_accessors.copy_text(page, limit=4000)
            word_count = sum(len(c.split()) for c in copy)
            plan = plans.get(row['id']) or {}
            url = row.get('url') or page.get('url') or '/'
            absolute = url if url.startswith('http') else ((origin or '') + url if origin else url)
            reasons = linkable_asset_reasons(title, headings, copy, word_count)
            pages.append(TargetPage(page_id=row['id'], url=absolute, title=title, headings=headings,
                                    primary_keyword=plan.get('primary'), secondary_keywords=list(plan.get('secondary') or [])[:8],
                                    intent=plan.get('intent'), word_count=word_count, is_linkable_asset=bool(reasons),
                                    asset_reasons=reasons))
            all_links.extend(page_field_accessors.links_out(page))
        outbound = Counter()
        for link in all_links:
            href = link.get('href') if isinstance(link, dict) else None
            if isinstance(href, str) and href.startswith(('http://', 'https://')):
                host = url_hostname_without_www_or_empty(href)
                if host and host != domain:
                    outbound[host] += 1
        signals = reports.site_signal_summary()
        local = signals.result_of(exploration_signals.LOCAL_BUSINESS_PRESENCE_COLLECTOR) or {}
        found = local.get('found_signals') or []
        found_ids = set(found) if isinstance(found, list) else set((found or {}).keys()) if isinstance(found, dict) else set()
        brand_signals = signals.result_of(exploration_signals.BRAND_ENTITY_SIGNALS_COLLECTOR) or {}
        social = sorted(set(profile_urls([l for l in all_links if isinstance(l, dict)]))
                        | set(brand_signals.get('social_profiles') or []) | set(brand_signals.get('same_as_urls') or []))
        competitor_urls = sorted({u for plan in plans.values() for u in (plan.get('competitor_urls') or []) if isinstance(u, str)})
        variants = [v for v in dict.fromkeys([brand, (brand or '').replace(' ', ''), (domain or '').split('.')[0]]) if v and len(v) > 2]
        return TargetSiteProfile(
            origin=origin, domain=domain, brand=brand, brand_variants=variants,
            site_type=business.get('site_type') or site_type_guess(reports, brand), offering=business.get('offering'),
            audience=list(business.get('audience') or []), seed_topics=list(business.get('seed_topics') or []),
            market_country=market.get('country'), market_language=market.get('language_code') or market.get('language'),
            pages=pages, social_profiles=social, outbound_domains=dict(outbound.most_common(50)),
            named_competitors=sorted({c for c in list(business.get('competitors') or []) + list(extra_competitors) if c}),
            keyword_competitor_urls=competitor_urls,
            local_business={'applicable': bool(found_ids & set(LOCAL_SIGNAL_IDS)), 'found_signals': sorted(found_ids),
                            'gaps': local.get('gaps') or []},
            warnings=warnings)
