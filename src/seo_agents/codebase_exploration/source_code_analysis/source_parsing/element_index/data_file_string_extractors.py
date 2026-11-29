"""Data-file string readers (JSON, YAML, TOML, gettext PO) and DataFileStringExtractorFactory, which picks one by suffix.

Each reader yields (JSON pointer, string value, line) for every string scalar, with exact lines where possible.
"""

from __future__ import annotations

import json
import re

from seo_agents.codebase_exploration.source_code_analysis.repository_snapshot.source_index import pointer_escape


def json_string_lines(text):
    """(pointer, string value, line) for every string scalar, from the token stream (exact lines)."""
    decoder = json.JSONDecoder()
    position, line_starts = 0, [0]
    for index, char in enumerate(text):
        if char == '\n':
            line_starts.append(index + 1)
    from bisect import bisect_right

    def line_of(offset):
        return bisect_right(line_starts, offset)

    def skip(i):
        while i < len(text) and text[i] in ' \t\r\n':
            i += 1
        return i

    def value(i, pointer):
        i = skip(i)
        char = text[i] if i < len(text) else ''
        if char == '{':
            i = skip(i + 1)
            if text[i] == '}':
                return i + 1
            while True:
                key, i = decoder.raw_decode(text, skip(i))
                i = skip(i)
                i = value(i + 1, pointer + '/' + pointer_escape(key))  # skip ':'
                i = skip(i)
                if text[i] == ',':
                    i += 1
                    continue
                return i + 1
        if char == '[':
            i = skip(i + 1)
            if text[i] == ']':
                return i + 1
            index = 0
            while True:
                i = skip(value(i, pointer + '/' + str(index)))
                index += 1
                if text[i] == ',':
                    i += 1
                    continue
                return i + 1
        parsed, end = decoder.raw_decode(text, i)
        if isinstance(parsed, str):
            found.append((pointer, parsed, line_of(i)))
        return end

    found = []
    try:
        value(position, '')
    except (ValueError, IndexError, RecursionError):
        return [(pointer, v, None) for pointer, v in json_strings(json.loads(text))]
    return found


def json_strings(value, pointer=''):
    if isinstance(value, dict):
        for key, child in value.items():
            yield from json_strings(child, pointer + '/' + pointer_escape(key))
    elif isinstance(value, list):
        for index, child in enumerate(value):
            yield from json_strings(child, pointer + '/' + str(index))
    elif isinstance(value, str):
        yield pointer, value


def yaml_strings(text, line_offset=0):
    """Minimal YAML reader for scalar strings: maps, lists, quoted/plain/block scalars.

    Not a full YAML parser (anchors/flow collections are skipped); good enough to
    locate copy in front matter, i18n catalogs and data files with exact lines.
    Yields (JSON pointer, string, line); the line scanning is YamlScalarLineScanner.
    """
    yield from YamlScalarLineScanner(text, line_offset).strings()


class YamlScalarLineScanner:
    """One pass over YAML lines, tracking the open mappings / lists on an indentation stack.

    Per non-blank, non-comment line: close_finished_blocks() pops what the indentation ended, then the line is
    a list item (list_item) or a `key: value` entry (mapping_entry); a `|` / `>` value reads its block scalar
    (block_scalar_text). Each yields (pointer, string, line) for every string scalar it finds."""

    BLOCK_SCALAR_INDICATORS = {'|', '>', '|-', '>-', '|+', '>+'}

    def __init__(self, text, line_offset=0):
        self.lines = text.splitlines()
        self.line_offset = line_offset
        self.index = 0                      # next line to read
        self.stack = [(-1, '', False)]      # (indent, pointer, opened by a key with an empty value)
        self.list_counters = {}             # (list pointer, indent) -> last item position

    def strings(self):
        """Every (pointer, string, line) of the text, in line order."""
        while self.index < len(self.lines):
            raw = self.lines[self.index]
            number = self.index + 1 + self.line_offset
            self.index += 1
            if not raw.strip() or raw.lstrip().startswith('#'):
                continue
            indent = len(raw) - len(raw.lstrip(' '))
            body = raw.strip()
            parent = self.close_finished_blocks(indent, body)
            if body.startswith('- ') or body == '-':
                yield from self.list_item(body, indent, parent, number)
            else:
                yield from self.mapping_entry(body, indent, parent, number)

    def close_finished_blocks(self, indent, body):
        """Pop the blocks this line's indentation closes; return the pointer of the block the line belongs to."""
        stack = self.stack
        is_item = body.startswith('- ') or body == '-'
        # `key:` followed by `- item` at the SAME indent is still that key's list (common YAML style).
        while stack and (indent < stack[-1][0] or (indent == stack[-1][0] and not (is_item and stack[-1][2]))):
            stack.pop()
        return stack[-1][1] if stack else ''

    def list_item(self, body, indent, parent, number):
        """`- value` or `- key: value`: the item's position under `parent`, then its scalar (or a new open block)."""
        key_pointer = parent
        position = self.list_counters.get((key_pointer, indent), -1) + 1
        self.list_counters[(key_pointer, indent)] = position
        pointer = key_pointer + '/' + str(position)
        rest = body[2:].strip() if body.startswith('- ') else ''
        self.stack.append((indent + 1, pointer, False))
        if not rest:
            return
        item = re.match(r'''^(["']?)([^"':#][^:#]*?)\1\s*:\s*(.*)$''', rest)
        if item:
            key, value = item.group(2).strip(), item.group(3)
            child = pointer + '/' + pointer_escape(key)
            scalar = _yaml_scalar(value)
            if scalar is not None:
                yield child, scalar, number
            else:
                self.stack.append((indent + 2, child, True))
            return
        scalar = _yaml_scalar(rest)
        if scalar is not None:
            yield pointer, scalar, number

    def mapping_entry(self, body, indent, parent, number):
        """`key: value`: a scalar, a block scalar (`|` / `>`), or an empty value that opens a nested block."""
        match = re.match(r'''^(["']?)([^"'#][^#]*?)\1\s*:(?:\s+(.*))?$''', body)
        if not match:
            return
        key = match.group(2).strip()
        value = (match.group(3) or '').strip()
        pointer = parent + '/' + pointer_escape(key)
        if value in self.BLOCK_SCALAR_INDICATORS:
            joined = self.block_scalar_text(indent, value)
            if joined:
                yield pointer, joined, number
            return
        scalar = _yaml_scalar(value) if value else None
        if scalar is not None:
            yield pointer, scalar, number
        else:
            self.stack.append((indent, pointer, not value))

    def block_scalar_text(self, indent, indicator):
        """Consume the more-indented (or blank) lines after a `|` / `>` key; literal `|` keeps newlines, `>` folds."""
        lines = self.lines
        block = []
        while self.index < len(lines) and (not lines[self.index].strip() or len(lines[self.index]) - len(lines[self.index].lstrip(' ')) > indent):
            block.append(lines[self.index].strip())
            self.index += 1
        return ('\n' if indicator.startswith('|') else ' ').join(block).strip()


def _yaml_scalar(value):
    value = value.strip()
    if not value or value.startswith(('&', '*', '{', '[', '!')):
        return None
    if value[0] in '"\'' and value[-1:] == value[0] and len(value) >= 2:
        return value[1:-1]
    value = re.split(r'\s+#', value, maxsplit=1)[0].strip()
    if value.lower() in {'true', 'false', 'null', '~', 'yes', 'no'} or re.fullmatch(r'-?\d+(?:\.\d+)?', value):
        return None
    return value


def toml_strings(text, line_offset=0):
    table = ''
    for number, line in enumerate(text.splitlines(), 1 + line_offset):
        header = re.match(r'^\s*\[\[?([^\]]+)\]\]?\s*$', line)
        if header:
            table = '/' + '/'.join(part.strip().strip('"') for part in header.group(1).split('.'))
            continue
        match = re.match(r'''^\s*([\w\-."]+)\s*=\s*(["'])(.*)\2\s*(?:#.*)?$''', line)
        if match:
            yield table + '/' + match.group(1).strip('"'), match.group(3), number


def po_strings(text):
    msgid, line_of = None, 0
    for number, line in enumerate(text.splitlines(), 1):
        match = re.match(r'^msgid\s+"(.*)"\s*$', line)
        if match:
            msgid, line_of = match.group(1), number
            continue
        match = re.match(r'^msgstr\s+"(.*)"\s*$', line)
        if match and msgid:
            yield msgid, match.group(1) or msgid, line_of
            msgid = None


class JsonStringExtractor:
    """`.json`: every string scalar with its exact line; None when the file is not valid JSON."""

    is_gettext_catalog = False

    def strings(self, source):
        try:
            json.loads(source)
        except ValueError:
            return None
        return list(json_string_lines(source))


class YamlStringExtractor:
    """`.yml` / `.yaml`: scalar strings of maps, lists and block scalars."""

    is_gettext_catalog = False

    def strings(self, source):
        return list(yaml_strings(source))


class TomlStringExtractor:
    """`.toml`: quoted string values under their table path."""

    is_gettext_catalog = False

    def strings(self, source):
        return list(toml_strings(source))


class GettextPoStringExtractor:
    """`.po`: (msgid, msgstr, line) translation pairs; they go straight into the i18n catalog."""

    is_gettext_catalog = True

    def strings(self, source):
        return po_strings(source)


# Registry: data-file suffix -> extractor class. The one place to add a data-file format (Open/Closed).
EXTRACTOR_CLASSES_BY_SUFFIX = {
    '.json': JsonStringExtractor,
    '.yml': YamlStringExtractor,
    '.yaml': YamlStringExtractor,
    '.toml': TomlStringExtractor,
    '.po': GettextPoStringExtractor,
}


class DataFileStringExtractorFactory:
    """Factory: the string extractor for a data-file suffix ('.json', '.yaml', ...), or None for other files."""

    def __init__(self, extractor_classes_by_suffix=None):
        self.extractor_classes_by_suffix = extractor_classes_by_suffix or EXTRACTOR_CLASSES_BY_SUFFIX

    def create(self, suffix):
        extractor_class = self.extractor_classes_by_suffix.get(suffix)
        return extractor_class() if extractor_class else None
