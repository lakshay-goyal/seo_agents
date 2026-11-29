"""Validates the model's business profile answer: brand and competitors must be grounded in the site packet.

validate_business_profile() returns a BusinessProfile or raises ValueError with a message the repair loop sends back
to the model. Competitor brand labels are added to excluded_terms so candidates never target competitor brands.
"""

from __future__ import annotations

import json
import re

from seo_agents.keyword_research.keyword_domain_models import BusinessProfile, Market
from seo_agents.keyword_research.keyword_candidate_generation.keyword_generation_limits import KEYWORD_GENERATION_LIMITS
from seo_agents.keyword_research.keyword_candidate_generation.keyword_text_checks import domain_label
from seo_agents.keyword_research.keyword_candidate_generation.metric_field_guard import metric_errors

BUSINESS_PROFILE_SITE_TYPES = ('personal', 'business', 'ecommerce', 'publisher', 'docs', 'saas', 'other')


def str_list(answer, key, limit=KEYWORD_GENERATION_LIMITS['PROFILE_LIST_MAX']):
    value = answer.get(key) or []
    if not isinstance(value, list) or not all(isinstance(v, str) for v in value):
        raise ValueError(f'"{key}" must be a list of strings')
    seen, out = set(), []
    for item in value:
        item = re.sub(r'\s+', ' ', item).strip()
        if item and item.lower() not in seen:
            seen.add(item.lower())
            out.append(item)
    return out[:limit]


def packet_text(site_packet):
    return json.dumps(site_packet, ensure_ascii=False, default=str).casefold()


def validate_business_profile(answer, site_packet, market=None):
    """Answer dict -> BusinessProfile grounded in the site packet (brand and competitors must appear in it)."""
    if not isinstance(answer, dict):
        raise ValueError('answer must be a JSON object')
    errors = metric_errors(answer)
    text = packet_text(site_packet)
    brand = re.sub(r'\s+', ' ', str(answer.get('brand') or '')).strip()
    if not brand:
        errors.append('"brand" is required')
    elif brand.casefold() not in text:
        errors.append(f'brand "{brand}" does not appear in the packet; copy it exactly as written there')
    site_type = str(answer.get('site_type') or '').strip().lower()
    if site_type not in BUSINESS_PROFILE_SITE_TYPES:
        errors.append(f'"site_type" must be one of {", ".join(BUSINESS_PROFILE_SITE_TYPES)}')
    offering = re.sub(r'\s+', ' ', str(answer.get('offering') or '')).strip()
    if not offering:
        errors.append('"offering" is required (one sentence)')
    elif len(offering) > KEYWORD_GENERATION_LIMITS['OFFERING_MAX_CHARS']:
        errors.append(f'"offering" must be <= {KEYWORD_GENERATION_LIMITS["OFFERING_MAX_CHARS"]} chars')
    lists = {}
    for key in ('audience', 'value_props', 'seed_topics', 'competitors', 'excluded_terms'):
        try:
            lists[key] = str_list(answer, key)
        except ValueError as error:
            errors.append(str(error))
            lists[key] = []
    for competitor in lists['competitors']:
        if competitor.casefold() not in text and domain_label(competitor) not in text:
            errors.append(f'competitor "{competitor}" is not mentioned in the packet; list only competitors named there')
    if not lists['seed_topics']:
        errors.append('"seed_topics" needs at least one topic taken from the packet')
    if errors:
        raise ValueError('; '.join(errors[:10]))
    excluded = list(lists['excluded_terms'])
    for competitor in lists['competitors']:
        label = domain_label(competitor)
        if label and label.lower() not in {e.lower() for e in excluded} and label.lower() != brand.lower():
            excluded.append(label)
    return BusinessProfile(brand=brand, site_type=site_type, offering=offering, audience=lists['audience'],
                           value_props=lists['value_props'], seed_topics=lists['seed_topics'],
                           competitors=lists['competitors'], excluded_terms=excluded, market=market or Market())
