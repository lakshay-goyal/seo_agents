"""Product / Offer facts: visible plan prices with their currency and billing unit, and a visible aggregate rating."""

from __future__ import annotations

import re

from seo_agents.seo_optimization.json_ld_structured_data.json_ld_vocabulary import THIRD_PARTY_REVIEWS, plain_text
from seo_agents.seo_optimization.json_ld_structured_data.visible_page_facts.page_text_facts import clean_label

SYMBOLS = {'US$': 'USD', '€': 'EUR', '£': 'GBP', '₹': 'INR',
           'A$': 'AUD', 'C$': 'CAD', 'CA$': 'CAD', 'AU$': 'AUD', 'S$': 'SGD', 'R$': 'BRL', 'NZ$': 'NZD', 'HK$': 'HKD'}
CODES = r'USD|EUR|GBP|INR|JPY|AUD|CAD|SGD|BRL|NZD|HKD|CHF|SEK|NOK|DKK|AED|ZAR|MXN|PLN'
MONEY = re.compile(r'(?:(?<![A-Za-z])(?P<sym>(?-i:US\$|CA\$|AU\$|NZ\$|HK\$|[ACSR]\$|Rs\.?)|\$|€|£|₹|¥)\s?(?P<amt>\d{1,3}(?:,\d{3})*(?:\.\d{1,2})?|\d+(?:\.\d{1,2})?)'
                   rf'|(?P<amt2>\d{{1,3}}(?:,\d{{3}})*(?:\.\d{{1,2}})?|\d+(?:\.\d{{1,2}})?)\s?(?P<code>(?-i:{CODES}))\b'
                   rf'|\b(?P<code2>(?-i:{CODES}))\s?(?P<amt3>\d{{1,3}}(?:,\d{{3}})*(?:\.\d{{1,2}})?|\d+(?:\.\d{{1,2}})?))'
                   r'(?:\s*(?:/|per|a|an)\s*(?P<unit>month|mo|year|yr|annum|user|seat|week|day|hour|license))?', re.I)
DOLLAR_REGIONS = {'us': 'USD', 'au': 'AUD', 'ca': 'CAD', 'nz': 'NZD', 'sg': 'SGD', 'hk': 'HKD', 'mx': 'MXN',
                  'ar': 'ARS', 'cl': 'CLP', 'co': 'COP', 'tw': 'TWD'}


def local_currency(symbol, lang):
    """Ambiguous symbols ($, ¥, Rs) resolved by the page locale; None when the locale does not decide it."""
    lang = (lang or '').lower().replace('_', '-')
    base, _, region = lang.partition('-')
    if symbol == '$':
        return DOLLAR_REGIONS.get(region) if region else ('USD' if base == 'en' else None)
    if symbol == '¥':
        return {'ja': 'JPY', 'zh': 'CNY'}.get(base)
    if symbol in ('Rs', 'Rs.'):
        return 'PKR' if base == 'ur' or region == 'pk' else ('INR' if base == 'hi' or region == 'in' else None)
    return None


BILLING_PERIOD_UNIT_CODES = {'month': 'MON', 'mo': 'MON', 'year': 'ANN', 'yr': 'ANN', 'annum': 'ANN', 'week': 'WEE', 'day': 'DAY',
                             'hour': 'HUR'}
FREE_PLAN = re.compile(r'(?i)\bfree\s+(?:plan|tier|forever|edition|version)\b|\bfree\s+for\s+(?:ever|individuals|teams)\b')
RATING = re.compile(r'(?P<value>[0-5](?:\.\d{1,2})?)\s*(?:/\s*5|out of\s*5)(?:\s*stars?)?', re.I)
RATING_COUNT = re.compile(r'(?P<count>\d{1,3}(?:,\d{3})*|\d+)\+?\s*(?:verified\s+)?(?P<kind>reviews|ratings)\b', re.I)


def _blocks(ctx):
    """(heading, level, tag, text) for every visible block, in reading order."""
    for s in ctx.get('sections') or []:
        for b in s.get('blocks') or []:
            if b.get('text'):
                yield s.get('heading'), s.get('level'), b.get('tag'), plain_text(b['text'])


def _amount(text):
    value = text.replace(',', '')
    return value[:-3] if value.endswith('.00') else value


NOT_PLAN = re.compile(r'(?i)\b(faqs?|questions?|answers?|compare|comparison|plans? and features|features? by plan|'
                      r'testimonials?|reviews?|customers?|calculator)\b|\?$')
BADGE = re.compile(r'(?i)\s*(?:recommended|most popular|popular|best value|new|save \d+%)\s*$')
UNIT_NEAR = re.compile(r'(?i)(?:/|per|a|an)\s*(month|mo|year|yr|annum)\b|\b(monthly|annually|yearly)\b')
PER_NEAR = re.compile(r'(?i)(?:/|per)\s*(user|seat|member|license)\b')


def _plan_name(heading):
    name = clean_label(heading)
    return clean_label(BADGE.sub('', name)) if name else None


def offers(ctx):
    """Visible plan prices: [{name, price, currency, unit, per, text}], one per plan section (the heading above the
    price names the plan). Strict: comparison tables, FAQ/question sections, headings that are themselves prices and
    prices with an unresolvable currency are skipped; the first price of a plan wins."""
    out, names = [], set()
    for s in ctx.get('sections') or []:
        heading = clean_label(s.get('heading')) or ''
        texts = [plain_text(b['text']) for b in s.get('blocks') or [] if b.get('text') and b.get('tag') not in ('td', 'th', 'caption')]
        text = ' '.join(texts)
        priced = MONEY.search(heading)
        if priced:  # "Freelancer, $29/mo": the plan name precedes the price, which is read from the heading first
            text = heading[priced.start():] + ' ' + text
            heading = re.sub(r'[\s,:;–—-]+$', '', heading[:priced.start()])
        name = _plan_name(heading)
        if not name or NOT_PLAN.search(name) or name in names:
            continue
        found = None
        for match in MONEY.finditer(text):
            symbol = match.group('sym')
            code = (match.group('code') or match.group('code2') or SYMBOLS.get(symbol or '')
                    or local_currency(symbol, ctx.get('lang')))
            amount = match.group('amt') or match.group('amt2') or match.group('amt3')
            if code and amount:
                after = text[match.end():match.end() + 60]
                unit = (match.group('unit') or '').lower() or None
                if unit not in BILLING_PERIOD_UNIT_CODES:
                    near = UNIT_NEAR.search(after)
                    unit = (near.group(1) or {'monthly': 'month', 'annually': 'year', 'yearly': 'year'}[near.group(2).lower()]).lower() \
                        if near else None
                per = (match.group('unit') or '').lower() if (match.group('unit') or '').lower() in ('user', 'seat', 'license') \
                    else ((PER_NEAR.search(after) or [None, None])[1] or '').lower() or None
                found = {'name': name, 'price': _amount(amount), 'currency': code.upper(), 'unit': BILLING_PERIOD_UNIT_CODES.get(unit),
                         'per': 'member' if per == 'member' else per, 'text': text[:300]}
                break
        if not found and (FREE_PLAN.search(text) or FREE_PLAN.search(name) or re.fullmatch(r'(?i)free', name)) \
                and not MONEY.search(text):
            found = {'name': name, 'price': '0', 'currency': None, 'unit': None, 'per': None, 'text': text[:300]}
        if found:
            names.add(name)
            out.append(found)
    return out


def subscription(rows):
    """Recurring or per-seat pricing: the product is software sold as a service."""
    return any(r.get('unit') or r.get('per') for r in rows or [])


def rating(ctx):
    """First-party aggregate rating visible on the page: {value, count, kind, third_party, text} or None."""
    for heading, _level, _tag, text in _blocks(ctx):
        value, count = RATING.search(text), RATING_COUNT.search(text)
        if value and count:
            return {'value': value.group('value'), 'count': int(count.group('count').replace(',', '')),
                    'kind': 'reviewCount' if count.group('kind').lower() == 'reviews' else 'ratingCount',
                    'third_party': bool(THIRD_PARTY_REVIEWS.search(text + ' ' + (heading or ''))), 'text': text}
    return None
