"""Readers for the results of checks that already ran on this page (`prior`) and for the page's keyword plan.

    RESEARCHED / HYPOTHESIS   where the page's queries came from (keyword research or a model hypothesis)
    intent_check_data(prior)  the intent check's `data` ({} when missing)
    researched_plan(ctx)      the page's researched keyword plan (None without a primary keyword)
    keywords_of(prior)        keyword roles the page targets: primary, secondary, questions, conversational, ...
    names_of(ctx, prior)      brand + entity names (never make a heading "cover" a question on their own)
    plan_of(prior)            the page plan check's `data`
    brand(ctx, prior)         the brand name (intent check, else the first brand candidate)
    site_type(ctx, prior)     personal | business | ecommerce | publisher | docs | other
"""

from __future__ import annotations

from seo_agents.seo_optimization.content_validation.content_policy import CONTENT_SITE_TYPES

RESEARCHED = 'keyword-research'
HYPOTHESIS = 'model-hypothesis'


def intent_check_data(prior):
    """The `data` dict of the prior intent check result ({} when missing)."""
    return (prior.get('intent') or {}).get('data') or {}


def researched_plan(ctx):
    """The page's researched keyword plan when it has a primary keyword (else None: model hypotheses are used)."""
    plan = ctx.get('keyword_plan')
    return plan if plan and plan.get('primary') else None


def keywords_of(prior):
    """Keyword roles the page targets (researched or hypothesis): {primary, secondary, questions, conversational, ...}."""
    intent = intent_check_data(prior)
    return {'primary': intent.get('primary_query'), 'secondary': list(intent.get('secondary_queries') or []),
            'questions': list(intent.get('user_questions') or []), 'conversational': list(intent.get('conversational') or []),
            'short_tail': list(intent.get('short_tail') or []), 'content_gaps': list(intent.get('content_gaps') or []),
            'source': intent.get('query_source')}


def names_of(ctx, prior):
    """Brand + entity names: shared words that must not on their own make a heading 'cover' a question."""
    return [brand(ctx, prior) or ''] + list(intent_check_data(prior).get('entities') or [])


def plan_of(prior):
    return (prior.get('page_plan') or {}).get('data') or {}


def brand(ctx, prior):
    return intent_check_data(prior).get('brand_name') or (ctx['brand_candidates'] or [None])[0]


def site_type(ctx, prior):
    found = intent_check_data(prior).get('site_type')
    return found if found in CONTENT_SITE_TYPES and ctx['site_type'] in ('other', None) else (ctx['site_type'] or found or 'other')
