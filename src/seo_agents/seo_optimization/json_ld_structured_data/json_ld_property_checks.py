"""Shared checks every JSON-LD node can need: the JsonLdIssueCollector, URL / text property checks, required
properties, the visibility test, and the nested Rating and Offer checks."""

from __future__ import annotations

from seo_agents.seo_optimization.json_ld_structured_data.json_ld_vocabulary import (
    ABS_URL, AVAILABILITY, CURRENCIES, ANY_HTML_TAG, UNFILLED_TEMPLATE_PLACEHOLDER, PRICE, is_ref, lowercase_unicode_words_without_tags, types_of)


class JsonLdIssueCollector:
    """Issue rows; a nested node's issue is attributed to the top-level node that owns it (so prune drops that)."""

    def __init__(self):
        self.rows = []
        self.owner = None

    def add(self, level, node, prop, message):
        self.rows.append({'level': level, 'id': self.owner or (node or {}).get('@id'), 'type': sorted(types_of(node or {})),
                          'prop': prop, 'message': message})


def wrap_in_list_unless_list(value):
    """`value` unchanged when it is a list, else `[value]` (None becomes [None])."""
    return value if isinstance(value, list) else [value]


def check_url_values(issues, node, prop, value):
    for item in wrap_in_list_unless_list(value):
        if isinstance(item, dict):
            continue  # nested ImageObject / ref - checked on its own
        if not isinstance(item, str) or not ABS_URL.match(item):
            issues.add('error', node, prop, f'must be an absolute http(s) URL, got {str(item)[:80]!r}')


def check_text_values(issues, node, prop, value, visible):
    for item in wrap_in_list_unless_list(value):
        if not isinstance(item, str):
            continue
        if not item.strip():
            issues.add('error', node, prop, 'empty text')
        elif ANY_HTML_TAG.search(item):
            issues.add('error', node, prop, 'contains HTML markup')
        elif UNFILLED_TEMPLATE_PLACEHOLDER.search(item):
            issues.add('error', node, prop, f'contains a placeholder or citation marker: {item[:60]!r}')


def is_visible(visible, text):
    return visible is None or not text or lowercase_unicode_words_without_tags(text) in visible


def require_property(issues, node, kinds, prop, level='error', message=None):
    """Adds an issue when `prop` is missing or empty on the node."""
    if node.get(prop) in (None, '', []):
        issues.add(level, node, prop, message or f'{"/".join(sorted(kinds))} requires {prop}')


def check_rating(issues, node, rating, visible):
    if is_ref(rating) or not isinstance(rating, dict):
        return
    best = rating.get('bestRating', 5)
    worst = rating.get('worstRating', 1)
    try:
        value, best, worst = float(rating.get('ratingValue')), float(best), float(worst)
    except (TypeError, ValueError):
        issues.add('error', rating, 'ratingValue', 'ratingValue/bestRating/worstRating must be numbers')
        return
    if not worst <= value <= best:
        issues.add('error', rating, 'ratingValue', f'{value} outside {worst}-{best}')
    if 'AggregateRating' in types_of(rating):
        count = rating.get('ratingCount', rating.get('reviewCount'))
        if count is None:
            issues.add('error', rating, 'ratingCount', 'AggregateRating needs ratingCount or reviewCount')
        elif not str(count).isdigit() or int(count) < 1:
            issues.add('error', rating, 'ratingCount', 'count must be a positive integer')


def check_offer(issues, node, offer):
    if is_ref(offer) or not isinstance(offer, dict):
        return
    kinds = types_of(offer)
    if 'AggregateOffer' in kinds:
        if offer.get('lowPrice') is None:
            issues.add('error', offer, 'lowPrice', 'AggregateOffer needs lowPrice')
        prices = [offer.get('lowPrice'), offer.get('highPrice')]
    else:
        spec = offer.get('priceSpecification') or {}
        prices = [offer.get('price', spec.get('price') if isinstance(spec, dict) else None)]
        if prices[0] is None:
            issues.add('needs_input', offer, 'price', 'Offer needs a price (0 when free)')
    for price in prices:
        if price is not None and not PRICE.match(str(price)):
            issues.add('error', offer, 'price', f'price must be a plain number with a dot decimal, got {price!r}')
    currency = offer.get('priceCurrency')
    if currency is None and any(p is not None and str(p) not in ('0', '0.0', '0.00') for p in prices):
        issues.add('error', offer, 'priceCurrency', 'a non-zero price needs priceCurrency')
    elif currency is not None and currency not in CURRENCIES:
        issues.add('error', offer, 'priceCurrency', f'not an ISO 4217 code: {currency!r}')
    if offer.get('availability') is not None and offer['availability'] not in AVAILABILITY:
        issues.add('error', offer, 'availability', f'unknown availability {offer["availability"]!r}')
