"""SoftwareApplication facts: is the product software / a web app, its feature list, category and operating systems."""

from __future__ import annotations

import re

from seo_agents.seo_optimization.json_ld_structured_data.visible_page_facts.page_text_facts import clean_label, current_h1

FEATURE_HEADING = re.compile(r'(?i)\b(features?|capabilit|what you get|benefits?|why choose|highlights|integrations?|'
                             r'what.s included|includes|key advantages)\b')
OS_NAMES = (('Windows', r'\bwindows\b'), ('macOS', r'\bmac ?os\b|\bmacos\b|\bos x\b'), ('Linux', r'\blinux\b'),
            ('Android', r'\bandroid\b'), ('iOS', r'\bios\b|\biphone\b|\bipad\b'), ('Web', r'\bweb[- ]based\b|\bin (?:the|your) browser\b|\bbrowser[- ]based\b'))
CATEGORY_HINTS = (('DeveloperApplication', r'\b(test(?:ing)?|automation|developers?|api|sdk|code|devops|ci/cd|debug\w*|qa|deploy\w*)\b'),
                  ('SecurityApplication', r'\b(security|antivirus|vpn|encryption|compliance)\b'),
                  ('DesignApplication', r'\b(design|prototype|figma|mockups?)\b'),
                  ('FinanceApplication', r'\b(accounting|invoic\w+|payroll|finance|payments?)\b'),
                  ('EducationalApplication', r'\b(learning|courses?|students?|education)\b'),
                  ('CommunicationApplication', r'\b(chat|messaging|email|video calls?)\b'),
                  ('ShoppingApplication', r'\b(shop|store|cart|checkout)\b'))
SOFTWARE_WORDS = re.compile(r'(?i)\b(software|saas|platform|app|application|api|sdk|cloud|automation|tool|plugin|extension|'
                            r'dashboard|no-code|low-code)\b')
WEB_APP = re.compile(r'(?i)\b(saas|cloud|web app|online|browser|no-code|low-code)\b')


def features(ctx, *, limit=20):
    """List items under a features/benefits heading (visible feature list)."""
    out = []
    for s in ctx.get('sections') or []:
        if FEATURE_HEADING.search(s.get('heading') or ''):
            out += [clean_label(b['text']) for b in s.get('blocks') or [] if b.get('tag') == 'li' and b.get('text')]
    return [f for f in dict.fromkeys(out) if f and len(f) <= 160][:limit]


def operating_systems(ctx):
    text = (ctx.get('corpus') or '').lower()
    return [name for name, pattern in OS_NAMES if re.search(pattern, text)]


def app_category(ctx, offering=None):
    """Google applicationCategory from what the product IS (title, H1, researched offering) - not the description,
    which lists features ("enhanced security controls" does not make a security app). Default BusinessApplication."""
    text = ' '.join(filter(None, [ctx.get('title'), offering, current_h1(ctx)])).lower()
    for category, pattern in CATEGORY_HINTS:
        if re.search(pattern, text):
            return category
    return 'BusinessApplication'


def is_software(ctx, offering=None):
    text = ' '.join(filter(None, [ctx.get('title'), ctx.get('description'), offering, current_h1(ctx)] + features(ctx)))
    return bool(SOFTWARE_WORDS.search(text))


def is_web_app(ctx, offering=None):
    text = ' '.join(filter(None, [ctx.get('title'), ctx.get('description'), offering, ctx.get('corpus')]))
    return bool(WEB_APP.search(text))
