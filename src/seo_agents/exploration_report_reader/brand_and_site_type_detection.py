"""Guesses the brand name, the sameAs profile URLs and the site type (personal, business, ecommerce, other).

Deterministic hints only: og:site_name, title segments, the exploration entity shard, Person JSON-LD.
LOGOISH (image src that looks like a logo or icon) is shared with the JSON-LD facts and the structured-data check.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
import re

from seo_agents.exploration_report_reader import page_field_accessors
from seo_agents.shared.workflow_support.ordered_rule_chain import first_matching_rule

TITLE_SPLIT = re.compile(r'\s+[|—–-]\s+|\s*\|\s*')
SOCIAL_OR_REFERENCE_SITE_URL = re.compile(r'(?i)^https?://(?:www\.)?(?:github\.com|gitlab\.com|linkedin\.com|x\.com|twitter\.com|mastodon\.[a-z.]+|'
                    r'bsky\.app|instagram\.com|facebook\.com|youtube\.com|medium\.com|dev\.to|dribbble\.com|behance\.net|'
                    r'stackoverflow\.com|threads\.net|tiktok\.com|crunchbase\.com|wikipedia\.org|wikidata\.org)/[^?#]+$')
NOT_PROFILE = re.compile(r'(?i)/(?:intent|share|sharer|blob|tree|issues|pull|status|watch|hashtag|search)/|/sharing/')
LOGOISH = re.compile(r'(?i)(?:logo|favicon|icon|sprite|badge|avatar-placeholder)')


def brand_candidates(reports):
    names = []
    for page in reports.pages.values():
        og = page_field_accessors.head_field(page, 'og') or {}
        if page_field_accessors.whitespace_collapsed_text_or_none(page_field_accessors.field_value(og.get('site_name'))):
            names.append(page_field_accessors.whitespace_collapsed_text_or_none(page_field_accessors.field_value(og.get('site_name'))))
        title = page_field_accessors.page_title(page)
        if title:
            parts = [p.strip() for p in TITLE_SPLIT.split(title) if p.strip()]
            if len(parts) > 1:
                names.append(parts[0] if page.get('url') == '/' else parts[-1])
            elif parts and len(parts[0].split()) <= 3:
                names.append(parts[0])  # a short separator-less title may be the brand; a full sentence never is
    entity = (reports.exploration or {}).get('entity') or {}
    if isinstance(entity, dict) and isinstance(entity.get('name'), str):
        names.insert(0, entity['name'])
    seen, out = set(), []
    for name in names:
        if name.lower() not in seen:
            seen.add(name.lower())
            out.append(name)
    return out[:5]


def profile_urls(links):
    """sameAs candidates: profile URLs only (no tweet intents, README blobs, share links; audit §7 brand)."""
    out = []
    for link in links:
        href = link.get('href') or ''
        if SOCIAL_OR_REFERENCE_SITE_URL.match(href) and not NOT_PROFILE.search(href) and href not in out:
            out.append(href.rstrip('/'))
    return out


def _exploration_entity(reports):
    return (reports.exploration or {}).get('entity') or {}


def _has_person_json_ld(reports):
    return any(isinstance(row, dict) and 'Person' in str(row.get('types') or row.get('@type'))
               for page in reports.pages.values() for row in page.get('structured_data') or [])


def _all_page_titles_lowercased(reports):
    return ' '.join(page_field_accessors.page_title(p) or '' for p in reports.pages.values()).lower()


def _person_like_brand(brand):
    return brand and len(brand.split()) in (2, 3) and all(w[:1].isupper() for w in brand.split())


@dataclass(frozen=True)
class SiteTypeRule:
    """One rule: matches(reports, brand) -> truthy when the site looks like `site_type`."""

    site_type: str
    matches: Callable[[object, object], object]


SITE_TYPE_RULES_IN_PRIORITY_ORDER = (
    SiteTypeRule('personal', matches=lambda reports, brand: isinstance(_exploration_entity(reports), dict)
                 and _exploration_entity(reports).get('type') in ('Person', 'person')),
    SiteTypeRule('business', matches=lambda reports, brand: isinstance(_exploration_entity(reports), dict)
                 and _exploration_entity(reports).get('type') in ('Organization', 'LocalBusiness', 'Corporation')),
    SiteTypeRule('personal', matches=lambda reports, brand: _has_person_json_ld(reports)),
    SiteTypeRule('personal', matches=lambda reports, brand: re.search(
        r'\b(portfolio|resume|cv|software engineer|developer|designer|photographer|writer)\b', _all_page_titles_lowercased(reports))
        and _person_like_brand(brand)),
    SiteTypeRule('ecommerce', matches=lambda reports, brand: re.search(r'\b(shop|store|cart|buy)\b', _all_page_titles_lowercased(reports))),
)


def site_type_guess(reports, brand):
    """personal | business | ecommerce | other from deterministic hints (entity shard, Person JSON-LD, person-like
    brand, shop words in titles): the first matching SITE_TYPE_RULES_IN_PRIORITY_ORDER rule; no match -> 'other'."""
    rule = first_matching_rule(SITE_TYPE_RULES_IN_PRIORITY_ORDER, reports, brand)
    return rule.site_type if rule else 'other'
