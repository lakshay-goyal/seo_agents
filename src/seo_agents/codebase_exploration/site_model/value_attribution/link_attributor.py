"""Attribute each served link (href + anchor) to its source: loop data entries, href-bearing literals, else a gap.

A heading or section that merely shares the link label is never a link location: anchors only come from
href-bearing elements, and array entries need the href and the label within two lines of each other.
"""

from __future__ import annotations

import re

from seo_agents.codebase_exploration.source_code_analysis.page_content.href_kind_rules import (ACTION_SCHEME_RULE, FRAGMENT_RULE, HrefKindRule, href_kind,
                                                                                         internal_if_own_host_else_absolute)
from seo_agents.codebase_exploration.site_model.value_attribution.comparable_values import casefolded_unescaped_text_or_empty, urlsplit_path_without_trailing_slash
from seo_agents.shared.exploration_contract.page_field_record import DATA_OR_TRANSLATION_EDIT_KINDS

LOWERCASE_LINK_AND_BUTTON_TAGS = {'a', 'link', 'nuxtlink', 'nuxt-link', 'routerlink', 'router-link', 'navlink', 'anchor', 'navitem', 'button'}
LINK_ATTRS = {'href', 'to', 'url', 'link', 'path', 'xlink:href'}
SCRIPT_SUFFIXES = ('.js', '.jsx', '.ts', '.tsx', '.mjs', '.cjs', '.vue', '.svelte', '.astro')
ATTR_ASSIGN = re.compile(r'\b(?:href|to|src)\s*=\s*\{?\s*$')


class LinkAttributor:
    """Links: match by href AND anchor AND DOM order, then search href-bearing candidates."""

    def __init__(self, ctx, candidate_finder, decider):
        self.ctx = ctx
        self.candidate_finder = candidate_finder
        self.decider = decider

    def is_link_element(self, element):
        """Link anchors may only come from href-bearing elements (or components rendering one)."""
        tag = (element.get('tag') or '').casefold()
        attrs = {name.casefold() for name in element.get('attrs', {})}
        if tag in LOWERCASE_LINK_AND_BUTTON_TAGS or attrs & LINK_ATTRS:
            return True
        parent = self.ctx.by_id.get(element.get('parent') or '', {})
        return (parent.get('tag') or '').casefold() in LOWERCASE_LINK_AND_BUTTON_TAGS or bool({n.casefold() for n in parent.get('attrs', {})} & LINK_ATTRS)

    def array_entry(self, href, anchor, files):
        """`{label: "About", href: "/about"}` entries in JS/TS/Vue/Svelte arrays rendered by a loop.

        The href literal and (when given) the label literal must sit within two lines of each other,
        so a heading or section that merely shares the label text never wins.
        """
        if not href:
            return []
        quoted = re.compile('([\'"`])' + re.escape(href) + r'\1')
        label = re.compile('([\'"`])' + re.escape(anchor.strip()) + r'\1', re.I) if anchor and anchor.strip() else None
        found = []
        for file in files:
            text = self.ctx.files.get(file)
            if not text or not file.endswith(SCRIPT_SUFFIXES):
                continue
            lines = text.splitlines()
            for number, line in enumerate(lines, 1):
                match = quoted.search(line)
                if not match or ATTR_ASSIGN.search(line[:match.start()]):  # `href="/x"` attribute: an element, not data
                    continue
                first = max(1, number - 2)
                window = lines[first - 1:number + 2]
                anchor_edit = None
                if label is not None:
                    hit = next((offset for offset, row in enumerate(window) if label.search(row)), None)
                    if hit is None:
                        continue
                    label_line = first + hit
                    anchor_edit = {'kind': 'literal', 'file': file, 'line': label_line,
                                   'col': label.search(lines[label_line - 1]).start(), 'scope': 'data', 'in_loop': True,
                                   'verify': 'grounded', 'via': 'array entry rendered in a loop'}
                edit = {'kind': 'literal', 'file': file, 'line': number, 'col': match.start(), 'end_col': match.end(),
                        'attr': 'href', 'scope': 'data', 'in_loop': True, 'verify': 'grounded', 'via': 'array entry rendered in a loop'}
                found.append({'href_edit': edit, 'anchor_edit': anchor_edit})
        return found

    def link_search(self, page, index, href, anchor, composition, page_files, context):
        """Edit locations for a rendered link: array entry by href+label, href-bearing literal, else gap."""
        ordered = sorted(composition | page_files, key=lambda f: (f not in page_files, f))
        entries = self.array_entry(href, anchor, ordered)
        if len(entries) == 1:
            return entries[0]['href_edit'], entries[0]['anchor_edit'] or entries[0]['href_edit'], 0.85
        by_href = self.candidate_finder.search(href, composition, page_files, attr_names=LINK_ATTRS) if href else []
        by_href = [c for c in by_href if c.get('attr') or c['kind'] in DATA_OR_TRANSLATION_EDIT_KINDS]
        by_anchor = self.candidate_finder.search(anchor, composition, page_files, element_filter=self.is_link_element) if anchor else []
        near = [c for c in by_href if any(a['file'] == c['file'] and abs(a['line'] - c['line']) <= 2 for a in by_anchor)]
        if len(entries) > 1 and not near:
            options = [{'id': 'c' + str(i + 1), **e['href_edit'], 'snippet': self.candidate_finder.snippet(e['href_edit']['file'], e['href_edit']['line'])}
                       for i, e in enumerate(entries[:10])]
            self.decider.gaps.append({'task': 'attribute_value', 'page_id': page['id'], 'url': page['url'], 'field': f'/links/out/{index}',
                                      'observed': anchor or href, 'candidates': options, 'template': page.get('template'), **context})
            return {**entries[0]['href_edit'], 'verify': 'heuristic'}, entries[0]['anchor_edit'], 0.45
        candidates = near or by_href or by_anchor
        if candidates:
            decided = self.decider.decide(page, f'/links/out/{index}', anchor or href, candidates, None, context=context)
            anchor_edit = decided['edit']
            if near or by_href:
                top = candidates[0]
                anchor_match = next((c for c in by_anchor if c['file'] == top['file'] and abs(c['line'] - top['line']) <= 2), None)
                anchor_edit = ({k: v for k, v in anchor_match.items() if k not in {'tier', 'el'}} | {'verify': 'grounded'}) if anchor_match else None
            return decided['edit'], anchor_edit, decided['confidence']
        decided = self.decider.unresolved(page, f'/links/out/{index}', anchor or href, 'rendered', context)
        return decided['edit'], decided['edit'], decided['confidence']

    def attribute_links(self, values, source, summary, method, composition, page_files, page):
        """Links: href AND anchor AND DOM order; a heading that shares the label is never a link location."""
        source_links = list(source['links']['out'])
        links = []
        observed_links = summary.get('links', [])
        for position, observed in enumerate(observed_links):
            href, anchor = observed.get('href'), observed.get('text') or ''
            record = {'href': href, 'resolved': observed.get('resolved'), 'anchor': anchor, 'aria_label': observed.get('aria_label'),
                      'rel': observed.get('rel'), 'target': observed.get('target'), 'section': observed.get('section'),
                      'in_main': observed.get('in_main'), 'kind': classify_href_by_own_hosts(href, self.ctx.own_hosts),
                      'visible': observed.get('visible'), 'img_alt': observed.get('img_alt') or None, 'method': method,
                      **({'title': observed['title']} if observed.get('title') else {})}
            if not href and observed.get('visible') is False:
                links.append({**record, 'edit': None, 'anchor_edit': None, 'confidence': 0.0, 'attributable': False,
                              'note': 'link without href that is not visibly rendered; not an edit target'})
                continue
            match = next((s for s in source_links if s.get('href') and casefolded_unescaped_text_or_empty(s.get('anchor')) == casefolded_unescaped_text_or_empty(anchor) and
                          urlsplit_path_without_trailing_slash(s.get('href')) == urlsplit_path_without_trailing_slash(href)), None) or \
                next((s for s in source_links if s.get('href') is None and anchor and casefolded_unescaped_text_or_empty(s.get('anchor')) == casefolded_unescaped_text_or_empty(anchor)), None) or \
                next((s for s in source_links if s.get('href') and urlsplit_path_without_trailing_slash(s.get('href')) == urlsplit_path_without_trailing_slash(href)
                      and (not anchor or not s.get('anchor') or casefolded_unescaped_text_or_empty(s.get('anchor')) == casefolded_unescaped_text_or_empty(anchor))), None)
            hint_edit = self.candidate_finder.hinted(observed.get('src_hint'), href, LINK_ATTRS)[0] if href else None
            if hint_edit:
                edit, anchor_edit, confidence = hint_edit, hint_edit, 0.98
            elif match is not None and (match.get('edit') or {}).get('kind') not in {None, 'add'}:
                source_links.remove(match)
                edit, anchor_edit, confidence = match['edit'], match.get('anchor_edit') or match['edit'], 0.9
            else:
                if match is not None:
                    source_links.remove(match)
                context = {'section': observed.get('section'), 'dom_path': observed.get('path'), 'href': href,
                           'neighbours': [l.get('text') for l in observed_links[max(0, position - 1):position + 2] if l is not observed][:2]}
                edit, anchor_edit, confidence = self.link_search(page, len(links), href, anchor, composition, page_files, context)
            links.append({**record, 'edit': edit, 'anchor_edit': anchor_edit, 'confidence': confidence})
        values['links'] = {'out': links, 'in_count': None, 'click_depth': None}


# Attributed href -> kind, first matching rule wins (no match -> 'internal'). Shares the action / fragment rules and the
# own-host test with page_value_extraction.classify_href_with_resources (href_kind_rules.py); only http(s) and
# protocol-relative URLs count as absolute here.
ATTRIBUTED_HREF_KIND_RULES_IN_PRIORITY_ORDER = (
    HrefKindRule('unresolved', matches=lambda href, own_hosts: href is None),
    ACTION_SCHEME_RULE,
    FRAGMENT_RULE,
    HrefKindRule(None, matches=lambda href, own_hosts: re.match(r'^https?://', href, re.I) or href.startswith('//'),
                 kind_for=internal_if_own_host_else_absolute),
)


def classify_href_by_own_hosts(href, own_hosts=()):
    """unresolved | action | fragment | internal | absolute for an attributed href (own hosts count as internal)
    (ATTRIBUTED_HREF_KIND_RULES_IN_PRIORITY_ORDER; no match -> internal)."""
    return href_kind(ATTRIBUTED_HREF_KIND_RULES_IN_PRIORITY_ORDER, href, own_hosts) or 'internal'
