"""Check 17 (deterministic): hreflang annotations and the <html lang> value.

Missing <html lang> is owned by `technical` (technical.lang); this check validates values and consistency.
"""

from __future__ import annotations

import re
from urllib.parse import urlsplit

from seo_agents.seo_optimization.change_proposals import change_operations
from seo_agents.exploration_report_reader.page_field_accessors import field_value
from seo_agents.seo_optimization.seo_check_framework.check_result_shape import check_result
from seo_agents.seo_optimization.seo_check_framework.base_seo_check import BaseSeoCheck

HREFLANG_I18N_CHECK_NAME = 'hreflang_i18n'
LANG_CODE = re.compile(r'^[a-z]{2,3}(-[a-z]{4})?(-([a-z]{2}|\d{3}))?$', re.I)  # <html lang> (BCP 47, 2-3 letter language)
HREFLANG_CODE = re.compile(r'^[a-z]{2}(-[a-z]{4})?(-([a-z]{2}|\d{3}))?$', re.I)  # hreflang: ISO 639-1 (2 letters) only
# Common mistakes -> the valid code.
REGION_FIXES = {'uk': 'gb', 'el': 'gr'}  # region subtags people confuse (en-UK -> en-GB)
LANG_FIXES = {'jp': 'ja', 'cn': 'zh', 'kr': 'ko', 'dk': 'da', 'cz': 'cs', 'gr': 'el', 'ua': 'uk', 'iw': 'he',
              'in': 'id', 'ji': 'yi'}
# Country codes used as a whole hreflang value.
COUNTRY_AS_LANG = {'gb': 'en-GB', 'us': 'en-US'}
# ISO 639-2/3 codes that have an ISO 639-1 equivalent (hreflang needs the 2-letter one; BCP 47 prefers it too).
ISO3_TO_1 = {'eng': 'en', 'fra': 'fr', 'fre': 'fr', 'deu': 'de', 'ger': 'de', 'spa': 'es', 'ita': 'it', 'por': 'pt', 'nld': 'nl',
             'dut': 'nl', 'jpn': 'ja', 'zho': 'zh', 'chi': 'zh', 'kor': 'ko', 'rus': 'ru', 'ara': 'ar', 'hin': 'hi', 'pol': 'pl',
             'swe': 'sv', 'dan': 'da', 'nor': 'no', 'fin': 'fi', 'tur': 'tr', 'ukr': 'uk', 'ces': 'cs', 'cze': 'cs', 'ell': 'el',
             'gre': 'el', 'heb': 'he', 'ind': 'id', 'vie': 'vi', 'tha': 'th'}


def valid_code(code, *, allow_default=True):
    """Valid <html lang> value (2-3 letter language)."""
    code = str(code or '').strip()
    return (allow_default and code.lower() == 'x-default') or bool(LANG_CODE.match(code))


def valid_hreflang(code):
    """Valid hreflang value: x-default or ISO 639-1 (2 letters) [+ script] [+ ISO 3166-1 alpha-2 / UN M.49 region]."""
    code = str(code or '').strip()
    return code.lower() == 'x-default' or bool(HREFLANG_CODE.match(code))


def suggest_code(code):
    """Best-effort valid replacement for an invalid/suspicious code (en_US -> en-US, en-UK -> en-GB, jp -> ja), else None."""
    text = str(code or '').strip().replace('_', '-')
    parts = [p for p in text.split('-') if p]
    if not parts or not re.fullmatch(r'[A-Za-z]{2,3}', parts[0]):
        return None
    if len(parts) == 1 and parts[0].lower() in COUNTRY_AS_LANG:
        return COUNTRY_AS_LANG[parts[0].lower()]
    first = parts[0].lower()
    lang = LANG_FIXES.get(first) or ISO3_TO_1.get(first) or first
    rest = []
    for part in parts[1:]:
        if re.fullmatch(r'[A-Za-z]{4}', part):
            rest.append(part.title())
        elif re.fullmatch(r'[A-Za-z]{2}', part):
            rest.append(REGION_FIXES.get(part.lower(), part.lower()).upper())
        elif re.fullmatch(r'\d{3}', part):
            rest.append(part)
        else:
            return None
    fixed = '-'.join([lang] + rest)
    return fixed if LANG_CODE.match(fixed) and fixed != str(code).strip() else None


def suspicious(code):
    """Valid-looking but almost certainly wrong: en-UK (region UK is not ISO 3166), jp/cn/kr/gb/us country codes as languages,
    3-letter codes (eng) that have a 2-letter equivalent, underscores (en_US)."""
    text = str(code or '').strip().lower()
    parts = text.replace('_', '-').split('-')
    return '_' in text or (bool(parts) and (parts[0] in LANG_FIXES or parts[0] in ISO3_TO_1
                                            or (len(parts) == 1 and parts[0] in COUNTRY_AS_LANG)
                                            or (len(parts) > 1 and parts[-1] in REGION_FIXES)))


def hostname_and_path_key(url):
    """(lowercase hostname, path without trailing slash) for comparing hreflang URLs; None when empty/unparsable."""
    if not isinstance(url, str) or not url.strip():
        return None
    try:
        parts = urlsplit(url.strip())
        return (parts.hostname or '').lower(), parts.path.rstrip('/') or '/'
    except ValueError:  # e.g. 'https://[object Object]/x'
        return None


def self_entry(ctx, entries):
    """The hreflang entry that annotates THIS page: href path == page url (else the entry for the page language)."""
    own = (ctx.get('url') or '/').rstrip('/') or '/'
    for entry in entries:
        href = entry.get('href')
        if isinstance(href, str) and (hostname_and_path_key(href) or (None, None))[1] == own:
            return entry
    page_lang = str(field_value((ctx.get('head') or {}).get('lang')) or '').lower()
    return next((e for e in entries if page_lang and str(e.get('hreflang') or '').lower() == page_lang), None)


def is_english_site(page_primary, codes):
    """<html lang="en*">, or (no lang declared) another entry of the set is English. ctx['lang'] defaults to 'en'."""
    return page_primary == 'en' or (not page_primary and any(c.lower().split('-')[0] == 'en' for c in codes))


def invalid_code_findings(ctx, entries, codes, english, advice, changes):
    """Per entry: "uk" on an English site (means Ukrainian), and invalid / suspicious codes (a set_attr change when a
    valid code can be suggested and the attribute is editable, else advice)."""
    for entry, code in zip(entries, codes):
        if code.lower() == 'uk':
            if english:  # an English site using "uk" almost always means the United Kingdom
                advice.append(change_operations.advice(ctx, HREFLANG_I18N_CHECK_NAME, 'hreflang.uk', 'hreflang="uk" means Ukrainian, not the United Kingdom; if this '
                                         'URL is British English use "en-GB".', impact='medium', evidence={'href': entry.get('href')}))
            continue
        if valid_hreflang(code) and not suspicious(code):
            continue
        fixed = suggest_code(code)
        target = change_operations.target_of(entry.get('edit'), attr='hreflang')
        if fixed and target:
            changes.append(change_operations.make_change(ctx, HREFLANG_I18N_CHECK_NAME, 'technical.hreflang', code, fixed, op='set_attr', target=target,
                                           confidence=0.8, impact='medium',
                                           rationale=f'"{code}" is not a valid ISO 639-1 (2-letter) language (+ ISO 3166-1 region) '
                                                     'code; Google ignores invalid hreflang entries'))
        else:
            advice.append(change_operations.advice(ctx, HREFLANG_I18N_CHECK_NAME, f'hreflang.invalid_code.{code or "empty"}', f'hreflang="{code}" is invalid'
                                     + (f'; use "{fixed}"' if fixed else '') + ' (2-letter ISO 639-1 language, optional REGION, e.g. '
                                     'en or en-GB; "uk" is Ukrainian, the United Kingdom is GB; "eng" -> "en").', impact='medium',
                                     evidence={'href': entry.get('href')}))


def duplicate_and_relative_href_findings(ctx, entries, lowered, advice):
    """A code used more than once, and hrefs that are not absolute URLs."""
    duplicates = sorted({c for c in lowered if c and lowered.count(c) > 1})
    if duplicates:
        advice.append(change_operations.advice(ctx, HREFLANG_I18N_CHECK_NAME, 'hreflang.duplicate', f'hreflang codes used more than once: {", ".join(duplicates)}; '
                                 'each language/region must map to exactly one URL.', evidence={'codes': duplicates}))
    relative = [e.get('href') for e in entries if not re.match(r'(?i)^https?://', str(e.get('href') or ''))]
    if relative:
        advice.append(change_operations.advice(ctx, HREFLANG_I18N_CHECK_NAME, 'hreflang.relative', 'hreflang hrefs must be absolute URLs (https://host/path).',
                                 evidence={'hrefs': relative[:10]}))


def self_and_x_default_findings(ctx, mine, codes, lowered, advice):
    """No self-referencing entry for this page; several languages without x-default."""
    if mine is None:
        advice.append(change_operations.advice(ctx, HREFLANG_I18N_CHECK_NAME, 'hreflang.self', 'The hreflang set has no self-referencing entry for this page; each '
                                 'page must list itself as well as its alternates.', evidence={'codes': codes}))
    languages = {c.split('-')[0] for c in lowered if c and c != 'x-default'}
    if len(languages) > 1 and 'x-default' not in lowered:
        advice.append(change_operations.advice(ctx, HREFLANG_I18N_CHECK_NAME, 'hreflang.x_default', 'Several languages but no hreflang="x-default"; add one for '
                                 'users whose language is not covered (usually the language selector or main version).',
                                 impact='low', evidence={'languages': sorted(languages)}))


def canonical_alignment_findings(ctx, head, mine, advice):
    """The self hreflang URL must point at the canonical URL (same path)."""
    canonical = field_value(head.get('canonical'))
    if mine is not None and isinstance(canonical, str) and canonical.strip() and hostname_and_path_key(mine.get('href')) and hostname_and_path_key(canonical) \
            and hostname_and_path_key(mine.get('href'))[1] != hostname_and_path_key(canonical)[1]:
        advice.append(change_operations.advice(ctx, HREFLANG_I18N_CHECK_NAME, 'hreflang.canonical', 'The self hreflang URL differs from the canonical; hreflang must '
                                 'point at canonical URLs or Google ignores the set.', impact='medium',
                                 evidence={'hreflang': mine.get('href'), 'canonical': canonical}))


def return_tag_findings(ctx, advice):
    """Site-level hreflang return-tag issues (from exploration) that concern this page."""
    own = (ctx.get('url') or '/').rstrip('/') or '/'
    issues = ((ctx.get('site') or {}).get('hreflang') or {}).get('issues') if isinstance((ctx.get('site') or {}).get('hreflang'), dict) else None
    mine_issues = [i for i in issues or [] if isinstance(i, dict) and (i.get('page') == ctx.get('page_id')
                   or (isinstance(i.get('page'), str) and (hostname_and_path_key(i['page']) or (None, None))[1] == own))]
    if mine_issues:
        advice.append(change_operations.advice(ctx, HREFLANG_I18N_CHECK_NAME, 'hreflang.return_tags', 'hreflang return-tag problems: alternates must link back to this '
                                 'page with the same set; one-way annotations are ignored.', impact='high',
                                 evidence={'issues': mine_issues[:10]}))


def hreflang_findings(ctx, advice, changes, data):
    """Every hreflang finding, in report order; returns this page's own hreflang entry (or None)."""
    head = ctx.get('head') or {}
    entries = [e for e in head.get('hreflang') or [] if isinstance(e, dict)]
    data['hreflang_count'] = len(entries)
    if not entries:
        return None
    codes = [str(e.get('hreflang') or '').strip() for e in entries]
    page_primary = str(field_value(head.get('lang')) or '').strip().split('-')[0].lower()
    invalid_code_findings(ctx, entries, codes, is_english_site(page_primary, codes), advice, changes)
    lowered = [c.lower() for c in codes]
    duplicate_and_relative_href_findings(ctx, entries, lowered, advice)
    mine = self_entry(ctx, entries)
    self_and_x_default_findings(ctx, mine, codes, lowered, advice)
    canonical_alignment_findings(ctx, head, mine, advice)
    return_tag_findings(ctx, advice)
    return mine


def lang_findings(ctx, mine, advice, changes, data):
    head = ctx.get('head') or {}
    lang = field_value(head.get('lang'))
    lang = lang.strip() if isinstance(lang, str) else ''
    data['html_lang'] = lang or None
    if not lang:
        return  # missing lang is technical.lang
    if not valid_code(lang, allow_default=False) or suspicious(lang):
        fixed = suggest_code(lang)
        target = change_operations.target_of(head.get('lang'), attr='lang')
        changes.append(change_operations.make_change(ctx, HREFLANG_I18N_CHECK_NAME, 'technical.lang_value', lang, fixed or '[VERIFY: BCP 47 language code, e.g. en or en-GB]',
                                       op='set_attr', target=target, confidence=0.8 if fixed else 0.5, impact='medium',
                                       status='proposed' if fixed else 'needs_input',
                                       rationale=f'<html lang="{lang}"> is not a valid BCP 47 code; screen readers, translation and '
                                                 'search language detection use it'))
        return
    headers = (ctx.get('http') or {}).get('headers') if isinstance((ctx.get('http') or {}).get('headers'), dict) else {}
    content_language = str(headers.get('content-language') or '').split(',')[0].strip()
    primary = lang.split('-')[0].lower()
    if content_language and content_language.split('-')[0].lower() != primary:
        advice.append(change_operations.advice(ctx, HREFLANG_I18N_CHECK_NAME, 'i18n.content_language', f'<html lang="{lang}"> disagrees with the Content-Language '
                                 f'header ("{content_language}"); make them match.', impact='low',
                                 evidence={'html_lang': lang, 'content-language': content_language}))
    code = str((mine or {}).get('hreflang') or '').strip()
    if code and code.lower() != 'x-default' and code.split('-')[0].lower() != primary:
        advice.append(change_operations.advice(ctx, HREFLANG_I18N_CHECK_NAME, 'i18n.lang_hreflang', f'<html lang="{lang}"> disagrees with this page\'s own hreflang '
                                 f'("{code}").', evidence={'html_lang': lang, 'hreflang': code}))


def check_hreflang_i18n(ctx, prior=None, writer=None):
    changes, advice, data = [], [], {}
    mine = hreflang_findings(ctx, advice, changes, data)
    lang_findings(ctx, mine, advice, changes, data)
    return check_result(data=data, changes=changes, advice=advice)


class HreflangI18nCheck(BaseSeoCheck):
    """Check: hreflang codes, self/x-default/return tags, absolute hrefs, canonical alignment, <html lang> value (deterministic)."""

    name = 'hreflang_i18n'
    skill = 'hreflang-i18n'
    seo_category = 'technical'
    uses_model = False
    depends_on = ()

    def run(self, ctx, prior, writer):
        return check_hreflang_i18n(ctx, prior or {}, writer)
