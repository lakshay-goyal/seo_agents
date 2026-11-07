"""HtmlSummarizer: one page summary shape for every lens (raw HTML, rendered DOM, built file).

`summarize_html(html, url)` parses served/built HTML with the stdlib parser. The
Playwright lens (`page_renderer.py`) returns the same keys from the live DOM, plus
layout facts (rendered sizes, above-the-fold, visibility) only a browser knows.
Keeping one shape lets attribution, validators and the site model treat lenses
interchangeably and compare them field by field.
Head and media start tags (html, meta, link, title, script, img, iframe) are recorded by
HEAD_AND_MEDIA_TAG_RULES_IN_PRIORITY_ORDER: the first rule that matches a start tag records it.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from html.parser import HTMLParser
import json
import re
from urllib.parse import urljoin

from seo_agents.codebase_exploration.source_code_analysis.source_parsing.element_index.element_section_and_heading_inference import SEMANTIC_SECTION_TAGS
from seo_agents.codebase_exploration.source_code_analysis.source_parsing.element_index.markup_indexer import VOID_HTML_TAGS
from seo_agents.shared.workflow_support.ordered_rule_chain import first_matching_rule

LAYOUT_CHROME_TAGS = {'header', 'nav', 'footer', 'aside'}
TEXT_BLOCK_TAGS_WITH_PRE = {'p', 'li', 'h1', 'h2', 'h3', 'h4', 'h5', 'h6', 'blockquote', 'td', 'th', 'dd', 'dt', 'figcaption',
                            'summary', 'caption', 'pre', 'label', 'button'}
# Containers whose own text (not wrapped in a block tag) is still content: FAQ answers, cards and pricing tiles
# often put text straight into a <div>. Inline children's text counts as the container's own text.
CONTAINER_TAGS = {'div', 'section', 'article'}
INLINE_TAGS = {'a', 'span', 'strong', 'em', 'b', 'i', 'u', 'code', 'small', 'sup', 'sub', 'mark', 'abbr', 'time', 'q',
               'cite', 'br', 'wbr', 's', 'del', 'ins', 'kbd', 'var', 'bdi', 'bdo', 'data'}
OWN_TEXT_MIN_WORDS = 3
NON_TEXT_TAGS = {'script', 'style', 'noscript', 'template', 'svg', 'head', 'title'}


def whitespace_collapsed_string(value):
    """str(value) with whitespace runs collapsed to one space; falsy values (None, '', 0) -> ''."""
    return ' '.join(str(value or '').split())


def unicode_word_count(text):
    """Number of unicode words (letters/digits, inner apostrophes kept) in the text."""
    return len(re.findall(r"[^\W_]+(?:['’][^\W_]+)*", text or '', re.UNICODE))


def _record_html_lang(parser, tag, attrs, siblings):
    parser.out['lang'] = attrs.get('lang') or None


def _record_meta(parser, tag, attrs, siblings):
    parser.out['meta'].append({k: attrs.get(k) for k in ('name', 'property', 'content', 'http-equiv', 'charset', 'itemprop') if k in attrs})


def _record_head_link(parser, tag, attrs, siblings):
    parser.out['head_links'].append({k: attrs.get(k) for k in ('rel', 'href', 'hreflang', 'type', 'sizes', 'as', 'media') if k in attrs})
    if 'stylesheet' in (attrs.get('rel') or '').lower():
        parser.out['stylesheets'] += 1


def _start_title(parser, tag, attrs, siblings):
    parser.title_parts = []


def _record_script(parser, tag, attrs, siblings):
    parser.out['scripts'] += 1
    if (attrs.get('type') or '').lower() == 'application/ld+json':
        parser.script = []


def _record_image(parser, tag, attrs, siblings):
    parser.out['images'].append({'src': attrs.get('src'), 'resolved': parser._resolve(attrs.get('src')),
                                 'alt': attrs.get('alt') if 'alt' in attrs else None,
                                 'width': attrs.get('width'), 'height': attrs.get('height'),
                                 'loading': attrs.get('loading'), 'decoding': attrs.get('decoding'),
                                 'fetchpriority': attrs.get('fetchpriority'), 'srcset': attrs.get('srcset'),
                                 'sizes': attrs.get('sizes'), 'section': parser.section(), 'in_main': parser.in_main(),
                                 'path': parser.path() + f' > img:nth-of-type({siblings[tag]})',
                                 'src_hint': source_hint(attrs)})
    for ancestor in parser.stack:
        if ancestor['tag'] == 'a' and attrs.get('alt'):
            ancestor.setdefault('img_alt', []).append(attrs['alt'])


def _count_iframe(parser, tag, attrs, siblings):
    parser.out['iframes'] += 1


@dataclass(frozen=True)
class HeadAndMediaTagRule:
    """One head or media start tag the summary records.

    matches(parser, tag, attrs) -> truthy when the rule handles the tag; apply(parser, tag, attrs, siblings) records
    it (`siblings` = same-tag counts under the current parent, for the img path)."""

    name: str
    matches: Callable[[HTMLParser, str, dict], object]
    apply: Callable[[HTMLParser, str, dict, dict], None]


HEAD_AND_MEDIA_TAG_RULES_IN_PRIORITY_ORDER = (
    HeadAndMediaTagRule('<html lang>', matches=lambda parser, tag, attrs: tag == 'html', apply=_record_html_lang),
    HeadAndMediaTagRule('<meta>', matches=lambda parser, tag, attrs: tag == 'meta', apply=_record_meta),
    HeadAndMediaTagRule('<link> (stylesheets counted)', matches=lambda parser, tag, attrs: tag == 'link', apply=_record_head_link),
    HeadAndMediaTagRule('first <title> outside <svg>',
                        matches=lambda parser, tag, attrs: tag == 'title' and parser.out['title'] is None and not any(n['tag'] == 'svg' for n in parser.stack),
                        apply=_start_title),
    HeadAndMediaTagRule('<script> (JSON-LD captured)', matches=lambda parser, tag, attrs: tag == 'script', apply=_record_script),
    HeadAndMediaTagRule('<img>', matches=lambda parser, tag, attrs: tag == 'img', apply=_record_image),
    HeadAndMediaTagRule('<iframe>', matches=lambda parser, tag, attrs: tag == 'iframe', apply=_count_iframe),
)


class _RenderedHtmlSummaryParser(HTMLParser):
    """HTMLParser that collects one page summary: head tags, headings, text blocks, links, images, landmarks."""

    def __init__(self, url):
        super().__init__(convert_charrefs=True)
        self.url = url
        self.base = url
        self.stack = []
        self.counts = [{}]
        self.out = {'url': url, 'lang': None, 'title': None, 'meta': [], 'head_links': [], 'json_ld': [],
                    'headings': [], 'links': [], 'images': [], 'blocks': [], 'iframes': 0, 'scripts': 0,
                    'stylesheets': 0, 'inline_script_bytes': 0}
        self.title_parts = None
        self.script = None
        self.body_text, self.main_text = [], []
        self.landmarks = {'main': 0, 'nav': 0, 'issues': [], 'inside': {}}

    def under_main_excluding(self, node):
        return any((n['tag'] == 'main' or n['attrs'].get('role') == 'main') for n in self.stack if n is not node)

    def path(self):
        return ' > '.join(f"{n['tag']}:nth-of-type({n['nth']})" for n in self.stack[-6:])

    def section(self):
        return next((n['tag'] for n in reversed(self.stack) if n['tag'] in SEMANTIC_SECTION_TAGS), 'body')

    def in_chrome(self):
        return any(n['tag'] in LAYOUT_CHROME_TAGS for n in self.stack)

    def under_main(self):
        return any(n['tag'] == 'main' or n['attrs'].get('role') == 'main' for n in self.stack)

    def in_main(self):
        """Placeholder resolved in `summarize_html` once we know whether the page has a <main>:
        literal <main> ancestry when it does, otherwise "outside header/nav/footer/aside"."""
        return {'under_main': self.under_main(), 'in_chrome': self.in_chrome()}

    def handle_starttag(self, tag, attrs):
        attrs = {k.lower(): (v if v is not None else '') for k, v in attrs}
        siblings = self.counts[-1]
        siblings[tag] = siblings.get(tag, 0) + 1
        node = {'tag': tag, 'attrs': attrs, 'nth': siblings[tag], 'text': [], 'own': []}
        if tag == 'base' and attrs.get('href'):
            self.base = urljoin(self.url, attrs['href'])
        rule = first_matching_rule(HEAD_AND_MEDIA_TAG_RULES_IN_PRIORITY_ORDER, self, tag, attrs)
        if rule:
            rule.apply(self, tag, attrs, siblings)
        if tag in VOID_HTML_TAGS:
            return
        self.stack.append(node)
        self.counts.append({})
        if tag == 'a' and 'href' in attrs:
            node['link'] = {'href': attrs.get('href'), 'resolved': self._resolve(attrs.get('href')), 'text': None,
                            'aria_label': attrs.get('aria-label'), 'title': attrs.get('title'), 'rel': attrs.get('rel'),
                            'target': attrs.get('target'), 'section': self.section(), 'in_main': self.in_main(),
                            'path': self.path(), 'src_hint': source_hint(attrs)}
        if re.fullmatch(r'h[1-6]', tag):
            node['heading'] = {'level': int(tag[1]), 'text': None, 'section': self.section(), 'in_main': self.in_main(),
                               'path': self.path(), 'src_hint': source_hint(attrs)}
        if tag == 'main' or attrs.get('role') == 'main':
            self.landmarks['main'] += 1
            if self.in_chrome():
                self.landmarks['issues'].append({'issue': 'main-inside-chrome', 'path': self.path()})
        elif tag in LAYOUT_CHROME_TAGS:
            if self.under_main_excluding(node):
                key = tag + '-inside-main'
                self.landmarks['inside'][key] = self.landmarks['inside'].get(key, 0) + 1
        if tag == 'nav':
            self.landmarks['nav'] += 1

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)
        if tag not in VOID_HTML_TAGS:
            self.handle_endtag(tag)

    def handle_endtag(self, tag):
        if tag == 'title' and self.title_parts is not None:
            self.out['title'] = whitespace_collapsed_string(''.join(self.title_parts))
            self.title_parts = None
        if tag == 'script' and self.script is not None:
            raw = ''.join(self.script)
            self.out['json_ld'].append(parse_json_ld(raw))
            self.script = None
        for index in range(len(self.stack) - 1, -1, -1):
            if self.stack[index]['tag'] == tag:
                for node in reversed(self.stack[index:]):
                    self._close(node)
                del self.stack[index:]
                del self.counts[index + 1:]
                return

    def _close(self, node):
        text = whitespace_collapsed_string(''.join(node['text']))
        if 'link' in node:
            link = node['link']
            link['text'] = text
            if node.get('img_alt'):
                link['img_alt'] = node['img_alt']
            self.out['links'].append(link)
        if 'heading' in node:
            node['heading']['text'] = text
            self.out['headings'].append(node['heading'])
        own = whitespace_collapsed_string(''.join(node['own']))
        container = node['tag'] in CONTAINER_TAGS and unicode_word_count(own) >= OWN_TEXT_MIN_WORDS
        if container:
            text = own
        if (node['tag'] in TEXT_BLOCK_TAGS_WITH_PRE or container) and text and \
                not any(n['tag'] in TEXT_BLOCK_TAGS_WITH_PRE for n in self.stack[:-1] if n is not node):
            self.out['blocks'].append({'tag': node['tag'], 'text': text[:2000], 'section': next(
                (n['tag'] for n in reversed(self.stack) if n['tag'] in SEMANTIC_SECTION_TAGS and n is not node), 'body'),
                'in_main': self.in_main(), 'path': self.path(), 'src_hint': source_hint(node['attrs'])})

    def handle_data(self, data):
        if self.title_parts is not None:
            self.title_parts.append(data)
        if self.script is not None:
            self.script.append(data)
            return
        tags = {n['tag'] for n in self.stack}
        if tags & NON_TEXT_TAGS or any('hidden' in n['attrs'] or n['attrs'].get('aria-hidden') == 'true' for n in self.stack):
            if 'script' in tags:
                self.out['inline_script_bytes'] += len(data.encode())
            return
        for node in self.stack:
            node['text'].append(data)
        owner = next((n for n in reversed(self.stack) if n['tag'] not in INLINE_TAGS or n['tag'] in TEXT_BLOCK_TAGS_WITH_PRE), None)
        if owner is not None and owner['tag'] not in TEXT_BLOCK_TAGS_WITH_PRE:
            owner['own'].append(data)
        if data.strip() and 'body' in tags | {'body'}:
            self.body_text.append(data)
            if not self.in_chrome():
                self.main_text.append(data)

    def _resolve(self, href):
        if href is None:
            return None
        try:
            return urljoin(self.base, href.strip())
        except ValueError:
            return None


SOURCE_LOCATION = re.compile(r'^[^\s:"\'<>]+\.[A-Za-z0-9]+:\d+:\d+$')


def source_hint(attrs):
    """Build-instrumentation source location ("file:line:col") when the element carries one:
    data-seo-src (our Vite plugin), data-src only when it looks like a location (lazy-loaders use
    data-src for image URLs), react-dev-inspector and vite-plugin-vue-inspector attributes."""
    for key in ('data-seo-src', 'data-src', 'data-v-inspector'):
        value = attrs.get(key)
        if value and SOURCE_LOCATION.match(value):
            return value
    path, line = attrs.get('data-inspector-relative-path'), attrs.get('data-inspector-line')
    if path and line and str(line).isdigit():
        return f"{path}:{line}:{attrs.get('data-inspector-column') or 1}"
    return None


def parse_json_ld(raw):
    try:
        value = json.loads(raw)
    except ValueError as error:
        return {'valid': False, 'error': str(error)[:200], 'types': [], 'raw': raw[:4000]}
    types = []

    def collect(item):
        if isinstance(item, dict):
            kind = item.get('@type')
            if isinstance(kind, str):
                types.append(kind)
            elif isinstance(kind, list):
                types.extend(str(k) for k in kind)
            for child in item.values():
                if isinstance(child, (dict, list)):
                    collect(child)
        elif isinstance(item, list):
            for child in item:
                collect(child)
    collect(value)
    return {'valid': True, 'types': sorted(set(types)), 'value': value}


def summarize_html(html, url):
    parser = _RenderedHtmlSummaryParser(url)
    try:
        parser.feed(html or '')
        parser.close()
    except (AssertionError, ValueError):
        pass
    for node in reversed(parser.stack):
        parser._close(node)
    out = parser.out
    has_main = parser.landmarks['main'] > 0
    for key in ('headings', 'links', 'images', 'blocks'):
        for row in out[key]:
            where = row.get('in_main')
            if isinstance(where, dict):
                row['in_chrome'] = where['in_chrome']
                row['in_main'] = where['under_main'] if has_main else not where['in_chrome']
    issues = list(parser.landmarks['issues'])
    if parser.landmarks['main'] > 1:
        issues.insert(0, {'issue': 'multiple-main', 'count': parser.landmarks['main']})
    issues += [{'issue': key, 'count': count} for key, count in sorted(parser.landmarks['inside'].items())]
    out['landmarks'] = {'main': parser.landmarks['main'], 'nav': parser.landmarks['nav'], 'issues': issues}
    out['word_count'] = unicode_word_count(' '.join(parser.body_text))
    out['main_word_count'] = unicode_word_count(' '.join(parser.main_text))
    return derive_head_fields_from_meta_rows(out)


def derive_head_fields_from_meta_rows(out):
    """Derive head fields from meta/link lists; identical for every lens."""
    meta = out.get('meta') or []
    def meta_value(key, attr='name'):
        for row in meta:
            if (row.get(attr) or '').lower() == key and row.get('content') is not None:
                return row['content']
        return None
    out['description'] = meta_value('description')
    out['robots'] = meta_value('robots')
    out['viewport'] = meta_value('viewport')
    out['og'] = {row['property'][3:]: row.get('content') for row in meta
                 if (row.get('property') or '').lower().startswith('og:')}
    out['twitter'] = {(row.get('name') or row.get('property'))[8:]: row.get('content') for row in meta
                      if (row.get('name') or row.get('property') or '').lower().startswith('twitter:')}
    links = out.get('head_links') or []
    canonical = [row.get('href') for row in links if 'canonical' in (row.get('rel') or '').lower().split()]
    out['canonical'] = canonical[0] if canonical else None
    out['canonical_count'] = len(canonical)
    out['hreflang'] = [{'hreflang': row.get('hreflang'), 'href': row.get('href')} for row in links
                       if 'alternate' in (row.get('rel') or '').lower().split() and row.get('hreflang')]
    out['h1'] = [h['text'] for h in out.get('headings', []) if h['level'] == 1]
    return out


class HtmlSummarizer:
    """Tool: one page-summary shape (head, headings, text blocks, links, images, JSON-LD) for any HTML."""

    name = 'html_summary'

    def summarize(self, html, url):
        return summarize_html(html, url)
