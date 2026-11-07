"""Which kind of page this is for the on-page checks: home | article | about | contact | collection | other (or the
intent check's own answer when it is one of CONTENT_PAGE_TYPES).

The URL rules are PAGE_TYPE_RULES_IN_PRIORITY_ORDER (home flag, /blog/<post>, /about, /contact, a listing path):
the first rule whose test matches names the page type; no match -> 'other'.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
import re

from seo_agents.seo_optimization.content_validation.content_policy import CONTENT_PAGE_TYPES
from seo_agents.seo_optimization.seo_check_framework.prior_check_result_readers import intent_check_data
from seo_agents.shared.workflow_support.ordered_rule_chain import first_matching_rule


@dataclass(frozen=True)
class PageTypeRule:
    """One URL rule: matches(ctx, lowercased url) -> truthy when the page is `page_type`."""

    page_type: str
    matches: Callable[[dict, str], object]


PAGE_TYPE_RULES_IN_PRIORITY_ORDER = (
    PageTypeRule('home', matches=lambda ctx, url: ctx['is_home']),
    PageTypeRule('article', matches=lambda ctx, url: re.search(r'/(?:blog|posts?|articles?|news)/[^/]+', url)),
    PageTypeRule('about', matches=lambda ctx, url: re.search(r'/about', url)),
    PageTypeRule('contact', matches=lambda ctx, url: re.search(r'/contact', url)),
    PageTypeRule('collection', matches=lambda ctx, url: re.search(r'/(?:blog|posts|projects|work|bookshelf|shop|products)/?$', url)),
)


def page_type(ctx, prior):
    found = intent_check_data(prior).get('page_type')
    if found in CONTENT_PAGE_TYPES:
        return found
    url = ctx['url'].lower()
    rule = first_matching_rule(PAGE_TYPE_RULES_IN_PRIORITY_ORDER, ctx, url)
    return rule.page_type if rule else 'other'
