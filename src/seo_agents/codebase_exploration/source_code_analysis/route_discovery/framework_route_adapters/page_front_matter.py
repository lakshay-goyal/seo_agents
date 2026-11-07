"""Page front matter (YAML `---`, Hugo TOML `+++`, JSON `{...}`) as a flat {key: str | list} dict for route adapters."""

from __future__ import annotations

import re

from seo_agents.codebase_exploration.source_code_analysis.route_discovery.framework_route_adapters.source_bracket_matching import index_after_matching_bracket


def _unquoted_scalar_or_inline_list(value):
    """Front-matter value with quotes and trailing `# comment` removed; `[a, b]` becomes a list."""
    value = value.strip()
    if len(value) >= 2 and value[0] == value[-1] and value[0] in '"\'':
        return value[1:-1]
    value = re.sub(r'\s+#.*$', '', value)
    if value.startswith('[') and value.endswith(']'):
        return [_unquoted_scalar_or_inline_list(v) for v in re.findall(r'''"[^"]*"|'[^']*'|[^,\[\]]+''', value[1:-1]) if v.strip()]
    return value


def _yaml_front_matter(block):
    """Flat YAML subset: scalars, quoted strings, inline [a, b] lists, block `- item` lists, `|`/`>` blocks."""
    fields, lines = {}, block.splitlines()
    index = 0
    while index < len(lines):
        line = lines[index]
        pair = re.match(r'^([\w\-]+)\s*:\s*(.*)$', line)
        index += 1
        if not pair:
            continue
        key, rest = pair.group(1), pair.group(2).rstrip()
        if rest in {'|', '>', '|-', '>-', '|+', '>+'}:
            body = []
            while index < len(lines) and (lines[index].startswith((' ', '\t')) or not lines[index].strip()):
                body.append(lines[index].strip())
                index += 1
            joiner = '\n' if rest.startswith('|') else ' '
            fields[key] = joiner.join(b for b in body).strip()
        elif rest == '':
            items = []
            while index < len(lines) and re.match(r'^\s*-\s+', lines[index]):
                items.append(_unquoted_scalar_or_inline_list(re.sub(r'^\s*-\s+', '', lines[index])))
                index += 1
            fields[key] = items if items else ''
        else:
            fields[key] = _unquoted_scalar_or_inline_list(rest)
    return fields


def _toml_front_matter(block):
    fields = {}
    for line in block.splitlines():
        if line.strip().startswith('['):
            break  # nested tables are not page-level fields
        pair = re.match(r'^\s*([\w\-]+)\s*=\s*(.+?)\s*$', line)
        if pair:
            fields[pair.group(1)] = _unquoted_scalar_or_inline_list(pair.group(2))
    return fields


def parse_front_matter(source):
    """Page front matter as {key: str | list}: YAML `---`, Hugo TOML `+++` or JSON `{...}`."""
    source = source.lstrip('﻿')
    match = re.match(r'\A---[ \t]*\r?\n(.*?)\r?\n(?:---|\.\.\.)[ \t]*(?:\r?\n|\Z)', source, re.S)
    if match:
        return _yaml_front_matter(match.group(1))
    match = re.match(r'\A\+\+\+[ \t]*\r?\n(.*?)\r?\n\+\+\+[ \t]*(?:\r?\n|\Z)', source, re.S)
    if match:
        return _toml_front_matter(match.group(1))
    if source.startswith('{'):
        import json
        end = index_after_matching_bracket(source, 0)
        try:
            document = json.loads(source[:end])
        except ValueError:
            return {}
        if isinstance(document, dict):
            return {k: v if isinstance(v, (str, list)) else str(v) for k, v in document.items()
                    if isinstance(v, (str, list, int, float, bool))}
    return {}


def has_front_matter(source):
    return bool(re.match(r'\A﻿?(?:---|\+\+\+)[ \t]*\r?\n', source)) or source.startswith('{')


def as_string_list(value):
    """[] for empty values, else every item (or the single value) as a string in a list."""
    if not value:
        return []
    return [str(v) for v in value] if isinstance(value, list) else [str(value)]
