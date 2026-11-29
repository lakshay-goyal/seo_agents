"""MarkupIndexer: element records from masked markup (HTML, Vue/Svelte/Astro, every server template language).

Each record knows whether it repeats: loop attributes (v-for, *ngFor, x-for, th:each) are read here, template-language
loop directives ({% for %}, {#each}, @foreach, {{range}} ...) are tracked by TemplateLoopDirectiveTracker. Directive text
is recovered from the original source as `expr` parts.
"""

from __future__ import annotations

import html
from html.parser import HTMLParser
import re

from seo_agents.codebase_exploration.source_code_analysis.source_parsing.element_index.element_record_fields import MAX_ELEMENTS_PER_FILE, MAX_TEXT, contiguous_text, element_id, expression_facts, norm_text, span
from seo_agents.codebase_exploration.source_code_analysis.source_parsing.element_index.element_section_and_heading_inference import heading_level, section_for
from seo_agents.codebase_exploration.source_code_analysis.source_parsing.element_index.line_map import LineMap
from seo_agents.codebase_exploration.source_code_analysis.source_parsing.element_index.template_directive_masking import MASK
from seo_agents.codebase_exploration.source_code_analysis.source_parsing.element_index.template_loop_directive_tracker import TemplateLoopDirectiveTracker


VOID_HTML_TAGS = {'area', 'base', 'br', 'col', 'embed', 'hr', 'img', 'input', 'link', 'meta', 'param', 'source', 'track', 'wbr'}


ATTR_LOOP = [
    re.compile(r'^\s*\(?\s*(?P<param>\w+)(?:\s*,\s*(?P<index>\w+))?\s*\)?\s+(?:in|of)\s+(?P<source>[\w.$\[\]]+)'),  # v-for
    re.compile(r'^\s*let\s+(?P<param>\w+)\s+of\s+(?P<source>[\w.$\[\]]+)(?:\s*;\s*let\s+(?P<index>\w+)\s*=\s*index)?'),  # *ngFor
]


def loop_from_attrs(attrs):
    for name in ('v-for', '*ngFor', 'x-for', 'th:each'):
        value = attrs.get(name) or attrs.get(name.lstrip(':'))
        source = (value or {}).get('expr') or (value or {}).get('literal')
        if not source:
            continue
        for regex in ATTR_LOOP:
            match = regex.match(source.strip('"\''))
            if match:
                return {'param': match.group('param'), 'source': match.group('source'), 'index': match.groupdict().get('index'), 'syntax': name}
        return {'param': None, 'source': source[:120], 'syntax': name}
    return None


HTML_ATTRIBUTE_WITH_OPTIONAL_VALUE = re.compile(r'''([^\s"'>/=]+)(?:\s*=\s*(?:"([^"]*)"|'([^']*)'|([^\s"'=<>`]+)))?''', re.S)


class MarkupIndexer(HTMLParser):
    """Element records from masked markup; `original` recovers directive text."""

    def __init__(self, file, original, masked, language, sink):
        # convert_charrefs=False keeps every data chunk the same length as its source text,
        # so slices of `original` line up; entities arrive through handle_entityref/charref.
        super().__init__(convert_charrefs=False)
        self.file, self.original, self.masked, self.language = file, original, masked, language
        self.lines = LineMap(original)
        self.sink, self.stack = sink, []
        self.count = 0
        self.truncated = False
        self.loop_directives = TemplateLoopDirectiveTracker()   # open template loops / blocks ({% for %}, {{range}}, ...)

    def _attrs(self, start_offset, length):
        raw = self.original[start_offset:start_offset + length]
        masked_raw = self.masked[start_offset:start_offset + length]
        name_match = re.match(r'<\s*([^\s/>]+)', masked_raw)
        body_start = name_match.end() if name_match else 1
        attrs, dynamic = {}, False
        for match in HTML_ATTRIBUTE_WITH_OPTIONAL_VALUE.finditer(masked_raw, body_start):
            name = match.group(1)
            if name in {'/', '>'}:
                continue
            original_name = raw[match.start(1):match.end(1)]
            value_group = next((g for g in (2, 3, 4) if match.group(g) is not None), None)
            if MASK in name:
                dynamic = True
                continue
            if value_group is None:
                attrs[original_name] = {'flag': True}
                continue
            value = raw[match.start(value_group):match.end(value_group)]
            where = span(self.lines, start_offset + match.start(value_group), start_offset + match.end(value_group))
            bound = original_name.startswith((':', 'v-bind:', 'v-', '@', '[', '(', 'bind:', 'on:', 'x-bind:', 'th:'))
            if MASK in match.group(value_group) or bound:
                attrs[original_name.lstrip(':')] = expression_facts(value) | ({'binding': original_name} if bound else {}) | where
            else:
                attrs[original_name] = {'literal': html.unescape(value)} | where
        return attrs, dynamic

    def handle_starttag(self, tag, _attrs):
        if self.count >= MAX_ELEMENTS_PER_FILE:
            self.truncated = True
            return
        line, col = self.getpos()
        offset = self.lines.offset(line, col)
        raw = self.get_starttag_text() or ''
        attrs, dynamic = self._attrs(offset, len(raw))
        original_tag = re.match(r'<\s*([^\s/>]+)', self.original[offset:offset + len(raw)] or '<x')
        name = original_tag.group(1) if original_tag else tag
        component = bool(re.match(r'[A-Z]', name)) or name.startswith('x-') or (
            '-' in name and self.language in {'vue', 'svelte', 'astro', 'php', 'html', 'liquid'})
        parent = self.stack[-1] if self.stack else None
        record = {'id': element_id(self.file, line, col, name), 'file': self.file, 'line': line, 'col': col,
                  'lang': self.language, 'tag': name if component else tag,
                  'kind': 'component' if component else 'element', 'attrs': attrs,
                  'text': [], 'parent': parent['id'] if parent else None,
                  'section': section_for(name if component else tag, parent)}
        if dynamic:
            record['dynamic_attrs'] = True
        own_loop = loop_from_attrs(attrs)
        loop = own_loop or self.loop_directives.innermost_loop() or next(
            (n['loop'] for n in reversed(self.stack) if n.get('loop')), None)
        if loop:
            record['in_loop'], record['loop'] = True, dict(loop)
        level = heading_level(record)
        if level:
            record['heading_level'], record['heading_method'] = level
        self.sink.append(record)
        self.count += 1
        record['_buffer'] = []
        record['_segments'] = []
        if tag not in VOID_HTML_TAGS and not raw.rstrip().endswith('/>'):
            self.stack.append(record)
        else:
            self.finish(record, line)

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)

    def handle_endtag(self, tag):
        for index in range(len(self.stack) - 1, -1, -1):
            if self.stack[index]['tag'].lower() == tag.lower():
                line = self.getpos()[0]
                for node in reversed(self.stack[index:]):
                    self.finish(node, line)
                del self.stack[index:]
                return

    def finish(self, record, line):
        record['end_line'] = line
        for part in record['text']:
            part.pop('_raw', None)
            start, end = part.pop('_start', None), part.pop('_end', None)
            if start is not None and 'literal' in part:
                part.update(span(self.lines, start, end))
        literal = norm_text(''.join(record.pop('_buffer', [])))
        segments = record.pop('_segments', [])
        if literal:
            record['text_literal'] = literal[:MAX_TEXT]
            if segments and contiguous_text(self.original, segments):
                record['contiguous'] = True
                record['text_span'] = span(self.lines, segments[0][0], segments[-1][1])
            elif segments:
                record['contiguous'] = False
                record['segments'] = [{'text': norm_text(text), **span(self.lines, start, end)}
                                      for start, end, text in segments[:20]]

    def _segment(self, start, end, text):
        """Record one visible text run (exact source range) on every open element."""
        stripped = text.strip()
        if not stripped:
            return
        lead = len(text) - len(text.lstrip())
        start, end = start + lead, start + lead + len(text.strip())
        for node in self.stack:
            node['_segments'].append((start, end, stripped))

    def handle_data(self, data):
        if not data:
            return
        line, col = self.getpos()
        start = self.lines.offset(line, col)
        original = self.original[start:start + len(data)]
        if MASK in data and not any(n['tag'].lower() in {'script', 'style'} for n in self.stack):
            directive_text = ''.join(original[m.start():m.end()] + '\n' for m in re.finditer(MASK + '+', data))
            self.loop_directives.scan(directive_text)
        if not self.stack:
            return
        if any(n['tag'].lower() in {'script', 'style'} for n in self.stack):
            node = self.stack[-1]
            if node['tag'].lower() == 'script' and (node['attrs'].get('type') or {}).get('literal', '').lower() == 'application/ld+json':
                node.setdefault('raw_text', '')
                node['raw_text'] += original
            return
        parts = []
        for match in re.finditer(MASK + '+|[^' + MASK + ']+', data):
            chunk = match.group(0)
            if chunk[0] == MASK:
                parts.append(expression_facts(original[match.start():match.end()]))
            elif chunk.strip():
                lead = len(chunk) - len(chunk.lstrip())
                part_start = start + match.start() + lead
                parts.append({'literal': norm_text(chunk), '_raw': chunk, '_start': part_start, '_end': part_start + len(chunk.strip())})
                self._segment(start + match.start(), start + match.end(), chunk)
                for node in self.stack:
                    node['_buffer'].append(chunk)
            else:
                parts.append({'_space': True})
                for node in self.stack:
                    node['_buffer'].append(' ')
        if parts:
            self._add_parts(parts)

    def _add_parts(self, parts):
        node = self.stack[-1]
        for part in parts:
            previous = node['text'][-1] if node['text'] else None
            if part.get('_space'):
                if previous is not None and '_raw' in previous:
                    previous['_raw'] += ' '
                continue
            # Merge only runs that are adjacent in the source ("Caf" + "é", "Tom " + "&" + " Jerry"); a child
            # element or expression between them (`Some <b>bold</b> text`) keeps them as separate parts.
            adjacent = previous is not None and '_raw' in previous and 'literal' in part and (
                previous.get('_end') is None or part.get('_start') is None
                or not self.original[previous['_end']:part['_start']].strip())
            if adjacent:
                previous['_raw'] += part.get('_raw', part['literal'])
                previous['literal'] = norm_text(previous['_raw'])
                if part.get('_end') is not None:
                    previous['_end'] = part['_end']
            elif len(node['text']) < 40:
                node['text'].append(part)

    def _entity(self, text):
        if not self.stack or any(n['tag'].lower() in {'script', 'style'} for n in self.stack):
            if self.stack and self.stack[-1]['tag'].lower() == 'script' and 'raw_text' in self.stack[-1]:
                self.stack[-1]['raw_text'] += text
            return
        line, col = self.getpos()
        start = self.lines.offset(line, col)
        match = re.match(r'&#?\w+;?', self.original[start:start + 40])
        end = start + (len(match.group(0)) if match else 1)
        for node in self.stack:
            node['_buffer'].append(text)
        if text.strip():
            for node in self.stack:
                node['_segments'].append((start, end, text.strip()))
            self._add_parts([{'literal': norm_text(text), '_raw': text, '_start': start, '_end': end}])

    def handle_entityref(self, name):
        self._entity(html.unescape('&' + name + ';'))

    def handle_charref(self, name):
        self._entity(html.unescape('&#' + name + ';'))

    def close(self):
        super().close()
        for node in reversed(self.stack):
            self.finish(node, len(self.lines.starts))
        self.stack.clear()
