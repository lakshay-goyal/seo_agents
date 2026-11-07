"""JsxPageInventoryParser: one file's literal JSX markup -> page inventory lists (blocks, links, media, headings, metadata).

The markup comes from JsxLiteralMarkupBuilder (literal JSX rendered as HTML text); jsx_literal_attributes() reads the
literal attribute values of each start tag. Hidden content (script / style / head / noscript, hidden, aria-hidden)
is skipped. Part of the DEPRECATED opt-in path (offline mode='static' of deprecated_llm_category_extractors/).
"""

from html import unescape
from html.parser import HTMLParser
import re

JSX_LITERAL_ATTRIBUTE = re.compile(r'''([\w:-]+)\s*=\s*(?:"([^"]*)"|'([^']*)'|\{\s*("[^"]*"|'[^']*'|\d+|true|false)\s*\})''')
VOID_JSX_TAGS_WITH_SVG_IMAGE = {'img', 'image', 'source', 'track', 'input', 'meta', 'link', 'br', 'hr', 'area', 'embed', 'wbr'}
HIDDEN = {'script', 'style', 'head', 'noscript'}
MEDIA_TAG_NAMES = {'img', 'image', 'video', 'audio', 'source', 'track', 'iframe'}


def jsx_literal_attributes(raw):
    """{lowercased name: unescaped literal value} for JSX attributes, plus bare boolean flags as 'true'."""
    result = {}
    for m in JSX_LITERAL_ATTRIBUTE.finditer(raw):
        value = m[2] if m[2] is not None else m[3] if m[3] is not None else m[4]
        if m[4] is not None:
            value = value.strip('"\'')
        result[m[1].lower()] = unescape(value)
    for key in ('priority', 'preload', 'fill', 'controls', 'autoplay', 'muted', 'loop', 'hidden'):
        if re.search(r'\b' + key + r'\b(?!\s*=)', raw):
            result.setdefault(key, 'true')
    return result


class JsxPageInventoryParser(HTMLParser):
    """Reads one file's literal JSX markup (as HTML) into page inventory lists: text blocks, links, media, headings,
    metadata (<meta> / <link> / <title>) and landmark counts, each with its source_id / file / line / section."""

    def __init__(self, file):
        super().__init__(convert_charrefs=True)
        self.file = file
        self.stack = []
        self.blocks = []
        self.links = []
        self.media = []
        self.headings = []
        self.metadata = []
        self.landmarks = {}
        self.element_count = 0

    def handle_starttag(self, tag, attrs):
        raw = self.get_starttag_text()
        a = jsx_literal_attributes(raw)
        unresolved = [key for key, value in a.items() if value == '__SEO_UNRESOLVED__']
        a = {key: value for key, value in a.items() if key not in unresolved}
        self.element_count += 1
        node = {'source_id': f'{self.file}:{self.element_count}', 'tag': tag, 'attrs': a, 'parts': [], 'line': self.getpos()[0], 'section': next((n['tag'] for n in reversed(self.stack) if n['tag'] in {'nav', 'header', 'footer', 'main', 'article', 'aside', 'section'}), 'body')}
        if tag in {'main', 'article', 'section', 'nav', 'header', 'footer', 'aside'}:
            node['section'] = tag
            self.landmarks[tag] = self.landmarks.get(tag, 0) + 1
        if tag in {'input', 'button', 'textarea', 'select'}:
            for key in ('placeholder', 'aria-label', 'title'):
                if a.get(key):
                    self.blocks.append({**self.evidence(node), 'tag': tag, 'text': a[key], 'text_source': key})
        if tag in {'img', 'image'} and a.get('alt'):
            for ancestor in self.stack:
                if ancestor['tag'] == 'a':
                    ancestor.setdefault('image_labels', []).append(a['alt'])
        if tag in MEDIA_TAG_NAMES:
            a['unresolved_attributes'] = unresolved
            self.media.append({**self.evidence(node), 'kind': 'next-image' if tag == 'image' else tag, **a})
        if tag in {'meta', 'link'}:
            self.metadata.append({**self.evidence(node), **a})
        if tag not in VOID_JSX_TAGS_WITH_SVG_IMAGE:
            self.stack.append(node)

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)
        if tag not in VOID_JSX_TAGS_WITH_SVG_IMAGE:
            self.handle_endtag(tag)

    def evidence(self, node):
        return {'source_id': node['source_id'], 'file': self.file, 'line': node['line'], 'section': node['section']}

    def handle_data(self, data):
        if self.stack and self.stack[-1]['tag'] == 'title':
            self.stack[-1]['parts'].append(re.sub(r'\s+', ' ', data).strip())
            return
        if any(n['tag'] in HIDDEN or n['attrs'].get('hidden') == 'true' or n['attrs'].get('aria-hidden') == 'true' for n in self.stack):
            return
        text = re.sub(r'\s+', ' ', data).strip()
        if text and self.stack:
            node = self.stack[-1]
            self.blocks.append({**self.evidence(node), 'tag': node['tag'], 'text': text})
            for ancestor in self.stack:
                ancestor['parts'].append(text)

    def handle_endtag(self, tag):
        for i in range(len(self.stack) - 1, -1, -1):
            if self.stack[i]['tag'] == tag:
                closing = self.stack[i:]
                del self.stack[i:]
                for node in reversed(closing):
                    text = ' '.join(node['parts'])
                    a = node['attrs']
                    if node['tag'] in {'p', 'li', 'blockquote', 'address', 'figcaption'}:
                        for block in self.blocks:
                            if block['source_id'] == node['source_id']:
                                block['context_text'] = text
                    if node['tag'] in {'a', 'link'} and 'href' in a:
                        self.links.append({**self.evidence(node), 'href': a['href'], 'anchor_text': text, 'accessible_name': a.get('aria-label') or text or ' '.join(node.get('image_labels', [])), 'rel': a.get('rel'), 'target': a.get('target')})
                    if re.fullmatch(r'h[1-6]', node['tag']):
                        self.headings.append({**self.evidence(node), 'level': int(node['tag'][1]), 'text': text})
                    if node['tag'] == 'title':
                        self.metadata.append({**self.evidence(node), 'title': text})
                break
