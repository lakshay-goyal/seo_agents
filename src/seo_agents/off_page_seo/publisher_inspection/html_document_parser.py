"""Parse one publisher page (stdlib html.parser, no network): visible text, links with rel and context, head facts.

    parse_html_document(html, base_url) -> ParsedDocument

Used by every place that has to look at a third-party page: discovery (is the brand mentioned? which outbound links
does a resource page have?), publisher signals (editorial quality, spam footprints) and live backlink verification
(is our link still there, with which rel and anchor?).

A link's `context` is the visible text around it (about 160 characters each side): verification compares it between
checks to notice when a publisher rewrote the paragraph that holds the link.
"""

from __future__ import annotations

from bisect import bisect_left
from dataclasses import dataclass, field
from html.parser import HTMLParser
import re
from urllib.parse import urljoin

SKIPPED_TEXT_TAGS = {'script', 'style', 'noscript', 'template', 'svg'}
BLOCK_TAGS = {'p', 'div', 'li', 'td', 'th', 'section', 'article', 'header', 'footer', 'nav', 'aside', 'h1', 'h2',
              'h3', 'h4', 'h5', 'h6', 'br', 'tr', 'ul', 'ol', 'main', 'blockquote', 'figcaption'}
HIDDEN_STYLE = re.compile(r'display\s*:\s*none|visibility\s*:\s*hidden|font-size\s*:\s*0(?![.\d])', re.I)
CONTEXT_CHARS = 160
VOID_TAGS = {'br', 'img', 'hr', 'meta', 'link', 'input', 'source', 'area', 'base', 'col', 'embed', 'wbr', 'track'}


@dataclass
class ParsedLink:
    href: str                 # absolute URL
    text: str
    rel: list[str]
    hidden: bool
    in_footer_or_nav: bool
    context: str = ''
    position: int = 0         # character offset in the visible text


@dataclass
class ParsedDocument:
    base_url: str
    title: str | None = None
    lang: str | None = None
    meta: dict = field(default_factory=dict)          # lower-case name/property -> content
    canonical: str | None = None
    links: list[ParsedLink] = field(default_factory=list)
    text: str = ''
    headings: list[str] = field(default_factory=list)
    emails: list[str] = field(default_factory=list)   # from mailto: links only (published on purpose)
    time_datetimes: list[str] = field(default_factory=list)

    @property
    def word_count(self):
        return len(self.text.split())

    @property
    def meta_robots(self):
        return {t.strip() for t in (self.meta.get('robots') or '').lower().split(',') if t.strip()}


class _DocumentParser(HTMLParser):
    def __init__(self, base_url):
        super().__init__(convert_charrefs=True)
        self.doc = ParsedDocument(base_url=base_url)
        self.parts = []
        self.length = 0
        self.skip_depth = 0
        self.element_stack = []    # (tag, hidden, in footer/nav) for every open element
        self.open_link = None
        self.in_title = False
        self.heading_buffer = None

    # -------------------------------------------------------------- helpers
    def _append(self, text):
        self.parts.append(text)
        self.length += len(text)

    def _hidden(self):
        return any(hidden for _, hidden, _ in self.element_stack)

    def _in_region(self):
        return any(region for _, _, region in self.element_stack)

    # -------------------------------------------------------------- events
    def handle_starttag(self, tag, attrs):
        attributes = {k.lower(): (v or '') for k, v in attrs}
        if tag in SKIPPED_TEXT_TAGS:
            self.skip_depth += 1
            return
        if tag not in VOID_TAGS:
            hidden = 'hidden' in attributes or bool(HIDDEN_STYLE.search(attributes.get('style', ''))) \
                or attributes.get('aria-hidden') == 'true' and tag == 'a'
            self.element_stack.append((tag, hidden, tag in ('footer', 'nav')
                                       or attributes.get('role') in ('navigation', 'contentinfo')))
        if tag == 'html' and attributes.get('lang'):
            self.doc.lang = attributes['lang'].strip().lower()
        if tag == 'title':
            self.in_title = True
        if tag == 'meta':
            name = (attributes.get('name') or attributes.get('property') or '').lower()
            if name:
                self.doc.meta[name] = attributes.get('content', '')
        if tag == 'link' and 'canonical' in attributes.get('rel', '').lower().split():
            self.doc.canonical = urljoin(self.doc.base_url, attributes.get('href', '').strip())
        if tag in BLOCK_TAGS:
            self._append(' ')
        if tag in ('h1', 'h2', 'h3'):
            self.heading_buffer = []
        if tag == 'time' and attributes.get('datetime'):
            self.doc.time_datetimes.append(attributes['datetime'])
        if tag == 'a':
            if self.open_link is not None:   # <a> inside an unclosed <a>: browsers close the first one
                self.close_open_link()
            href = attributes.get('href', '').strip()
            if href.lower().startswith('mailto:'):
                address = href[7:].split('?', 1)[0].strip()
                if address and address not in self.doc.emails:
                    self.doc.emails.append(address)
            if href and not href.lower().startswith(('javascript:', 'mailto:', 'tel:', '#')):
                self.open_link = {'href': urljoin(self.doc.base_url, href), 'text': [], 'position': self.length,
                                  'rel': [r for r in re.split(r'[\s,]+', attributes.get('rel', '').lower()) if r],
                                  'hidden': self._hidden(), 'region': self._in_region()}
        if tag == 'img' and self.open_link is not None and attributes.get('alt'):
            self.open_link['text'].append(attributes['alt'])

    def close_open_link(self):
        link = self.open_link
        self.open_link = None
        self.doc.links.append(ParsedLink(href=link['href'], text=' '.join(' '.join(link['text']).split()),
                                         rel=link['rel'], hidden=link['hidden'], in_footer_or_nav=link['region'],
                                         position=link['position']))

    def handle_endtag(self, tag):
        if tag in SKIPPED_TEXT_TAGS:
            self.skip_depth = max(0, self.skip_depth - 1)
            return
        if tag == 'title':
            self.in_title = False
        if tag == 'a' and self.open_link is not None:
            self.close_open_link()
        if tag in ('h1', 'h2', 'h3') and self.heading_buffer is not None:
            heading = ' '.join(' '.join(self.heading_buffer).split())
            if heading:
                self.doc.headings.append(heading)
            self.heading_buffer = None
        if tag in BLOCK_TAGS:
            self._append(' ')
        # pop up to and including the matching open tag; elements left unclosed inside it (<p>, <li>) close with
        # it, as in a browser. An end tag with no matching open tag is ignored.
        if tag not in VOID_TAGS:
            for index in range(len(self.element_stack) - 1, -1, -1):
                if self.element_stack[index][0] == tag:
                    del self.element_stack[index:]
                    break

    def handle_data(self, data):
        if self.skip_depth:
            return
        if self.in_title:
            self.doc.title = ((self.doc.title or '') + data).strip() or None
            return
        if self.open_link is not None:
            self.open_link['text'].append(data)
        if self.heading_buffer is not None:
            self.heading_buffer.append(data)
        if not self._hidden():
            self._append(data)


def parse_html_document(html, base_url):
    parser = _DocumentParser(base_url)
    try:
        parser.feed(html or '')
        parser.close()
    except Exception:  # noqa: BLE001 - malformed HTML: keep what was parsed
        pass
    if parser.open_link is not None:   # an <a> never closed before the end of the document
        parser.close_open_link()
    raw = ''.join(parser.parts)
    # collapse whitespace while keeping link positions meaningful: positions are mapped through the same collapse
    collapsed, mapping = [], []
    previous_space = True
    for index, char in enumerate(raw):
        if char.isspace():
            if not previous_space:
                collapsed.append(' ')
                mapping.append(index)
            previous_space = True
        else:
            collapsed.append(char)
            mapping.append(index)
            previous_space = False
    text = ''.join(collapsed).strip()
    doc = parser.doc
    doc.text = text
    for link in doc.links:
        offset = min(bisect_left(mapping, link.position), len(text))  # mapping is increasing
        link.position = offset
        start, end = max(0, offset - CONTEXT_CHARS), min(len(text), offset + len(link.text) + CONTEXT_CHARS)
        link.context = text[start:end].strip()
    return doc
