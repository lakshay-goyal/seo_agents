"""Which page section an element sits in (main, nav, header, footer, ...) and which heading level it renders.

section_for(): semantic tags and well-known layout component names (SiteHeader, NavBar, Footer, ...) open a section;
everything else inherits its parent's. heading_level(): <h1>-<h6> tags, or a heading component's level prop
(HEADING_COMPONENT_PROPS: level / order / variant="h2" / as="h2" ...).
"""

from __future__ import annotations

import re


SEMANTIC_SECTION_TAGS = {'main', 'nav', 'header', 'footer', 'aside', 'article', 'section'}
COMPONENT_SECTIONS = {'header': 'header', 'siteheader': 'header', 'topbar': 'header', 'navbar': 'nav', 'nav': 'nav',
                      'navigation': 'nav', 'menu': 'nav', 'mainnav': 'nav', 'sidebar': 'aside', 'footer': 'footer',
                      'sitefooter': 'footer', 'main': 'main', 'article': 'article', 'layout': None}

HEADING_COMPONENT_PROPS = (('level', None), ('order', None), ('variant', 'h'), ('as', 'h'), ('component', 'h'), ('size', 'h'), ('tag', 'h'), ('el', 'h'))


def section_for(tag, parent):
    """The element's section: its own semantic / layout-component section, else its parent's ('body' at the root)."""
    lowered = tag.lower().replace('-', '').replace('_', '')
    if lowered in SEMANTIC_SECTION_TAGS:
        return lowered
    if lowered in COMPONENT_SECTIONS and COMPONENT_SECTIONS[lowered]:
        return COMPONENT_SECTIONS[lowered]
    return parent['section'] if parent else 'body'


def heading_level(record):
    """(level, method) for a heading tag or a heading component with a level prop; None otherwise."""
    tag = record['tag']
    if re.fullmatch(r'[hH][1-6]', tag):
        return int(tag[1]), 'tag'
    if record['kind'] != 'component' and tag.lower() not in {'div', 'span', 'p'}:
        return None
    for prop, prefix in HEADING_COMPONENT_PROPS:
        value = record['attrs'].get(prop, {})
        raw = value.get('literal') or (value.get('expr', '').strip('{} ') if 'expr' in value else '')
        if prefix:
            match = re.fullmatch(r'["\']?[hH]([1-6])["\']?', raw or '')
        else:
            match = re.fullmatch(r'["\']?([1-6])["\']?', raw or '') if re.search(r'(?i)head|title', tag) else None
        if match:
            return int(match.group(1)), 'component-prop:' + prop
    return None
