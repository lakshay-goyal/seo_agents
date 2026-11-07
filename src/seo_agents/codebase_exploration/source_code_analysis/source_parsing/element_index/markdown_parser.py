"""Markdown / MDX parser: headings, links, images and paragraphs as element records; front matter strings as data records."""

from __future__ import annotations

import re

from seo_agents.codebase_exploration.source_code_analysis.source_parsing.element_index.data_file_indexer import data_record
from seo_agents.codebase_exploration.source_code_analysis.source_parsing.element_index.data_file_string_extractors import toml_strings, yaml_strings
from seo_agents.codebase_exploration.source_code_analysis.source_parsing.element_index.element_record_fields import MAX_TEXT, element_id, norm_text


MARKDOWN = {'.md', '.markdown', '.mdx'}


YAML_OR_TOML_FRONT_MATTER_SAME_FENCES = re.compile(r'\A(---|\+\+\+)\s*\n(.*?)\n\1\s*(?:\n|\Z)', re.S)


def parse_markdown(file, source, sink, data_sink):
    fm = YAML_OR_TOML_FRONT_MATTER_SAME_FENCES.match(source)
    if fm:
        for pointer, value, line in yaml_strings(fm.group(2), line_offset=1) if fm.group(1) == '---' else toml_strings(fm.group(2), 1):
            data_sink.append(data_record(file, pointer, value, line, 'front-matter'))
    in_code = False
    for number, line in enumerate(source.splitlines(), 1):
        if fm and number <= fm.group(0).count('\n'):
            continue
        if line.lstrip().startswith(('```', '~~~')):
            in_code = not in_code
            continue
        if in_code:
            continue
        heading = re.match(r'^(#{1,6})\s+(.+?)\s*#*\s*$', line)
        if heading:
            level = len(heading.group(1))
            where = {'line': number, 'col': heading.start(2), 'end_line': number, 'end_col': heading.end(2)}
            plain = norm_text(heading.group(2))
            sink.append({'id': element_id(file, number, 0, 'h' + str(level)), 'file': file, 'line': number, 'col': 0,
                         'end_line': number, 'lang': 'markdown', 'tag': 'h' + str(level), 'kind': 'element', 'attrs': {},
                         'text': [{'literal': plain, **where}], 'text_literal': plain,
                         'contiguous': True, 'text_span': where,
                         'parent': None, 'section': 'main', 'heading_level': level, 'heading_method': 'markdown'})
        for match in re.finditer(r'(!?)\[([^\]]*)\]\(\s*<?([^)\s>]+)>?(?:\s+"([^"]*)")?\s*\)', line):
            image = bool(match.group(1))
            tag = 'img' if image else 'a'
            def at(group):
                return {'line': number, 'col': match.start(group), 'end_line': number, 'end_col': match.end(group)}
            attrs = {'src' if image else 'href': {'literal': match.group(3), **at(3)}}
            if image:
                attrs['alt'] = {'literal': match.group(2), **at(2)}
            if match.group(4):
                attrs['title'] = {'literal': match.group(4), **at(4)}
            record = {'id': element_id(file, number, match.start(), tag), 'file': file, 'line': number, 'col': match.start(),
                      'end_line': number, 'lang': 'markdown', 'tag': tag, 'kind': 'element', 'attrs': attrs,
                      'text': [] if image else [{'literal': norm_text(match.group(2)), **at(2)}], 'parent': None, 'section': 'main'}
            if not image and match.group(2).strip():
                record['text_literal'] = norm_text(match.group(2))
                record['contiguous'], record['text_span'] = True, at(2)
            sink.append(record)
        stripped = line.strip()
        if stripped and not heading and not stripped.startswith(('<', '|', '-', '*', '>', 'import ', 'export ')) and len(stripped) > 1:
            plain = norm_text(re.sub(r'!?\[([^\]]*)\]\([^)]*\)', r'\1', re.sub(r'[*_`]', '', stripped)))
            if re.search(r'[^\W\d_]{2}', plain):
                where = {'line': number, 'col': len(line) - len(line.lstrip()), 'end_line': number, 'end_col': len(line.rstrip())}
                exact = plain == norm_text(stripped)  # no inline markup: the source run equals the visible text
                sink.append({'id': element_id(file, number, 0, 'p'), 'file': file, 'line': number, 'col': 0, 'end_line': number,
                             'lang': 'markdown', 'tag': 'p', 'kind': 'element', 'attrs': {}, 'text': [{'literal': plain[:MAX_TEXT], **where}],
                             'text_literal': plain[:MAX_TEXT], 'parent': None, 'section': 'main', 'contiguous': exact,
                             **({'text_span': where} if exact else {'segments': [{'text': plain[:MAX_TEXT], **where}]})})
    return False
