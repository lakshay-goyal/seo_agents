"""Data and i18n files -> data-string records (`data`) and translation-catalog entries (`i18n`).

Also holds the data record shape and the visibility / exact-span helpers shared with Markdown front matter and the
data-flow pass.
"""

from __future__ import annotations

import hashlib
import json
import re
from pathlib import PurePosixPath

from seo_agents.codebase_exploration.source_code_analysis.repository_snapshot.source_index import pointer_unescape
from seo_agents.codebase_exploration.source_code_analysis.source_parsing.element_index.data_file_string_extractors import DataFileStringExtractorFactory
from seo_agents.codebase_exploration.source_code_analysis.source_parsing.element_index.element_record_fields import MAX_TEXT


I18N_PATH = re.compile(r'(?:^|/)(?:locales?|i18n|lang|languages|translations|messages|intl|l10n)(?:/|$)|(?:^|/)[a-z]{2}(?:[-_][A-Za-z]{2})?\.(?:json|ya?ml|po)$')
LOCALE_FROM_PATH = re.compile(r'(?:^|[/._-])([a-z]{2}(?:[-_][A-Z]{2})?)(?:\.default)?(?:\.schema)?\.(?:json|ya?ml|po)$')


NON_COPY_POINTER = re.compile(r'/(?:type|order|id|handle|key|icon|class|className|component|variant|color|template|layout)(?:/\d+)?$|^/order/')


def data_record(file, pointer, value, line, kind, **extra):
    return {'id': 'd_' + hashlib.sha1(f'{file}#{pointer}'.encode()).hexdigest()[:12], 'file': file, 'pointer': pointer,
            'line': line, 'value': value[:MAX_TEXT], 'kind': kind, **extra}


def first_line(text, value):
    if not value:
        return 1
    needle = json.dumps(value, ensure_ascii=False)[1:-1][:120]
    position = text.find(needle)
    if position < 0:
        position = text.find(value[:120])
    return text.count('\n', 0, position) + 1 if position >= 0 else 1


ASSET_VALUE = re.compile(r'(?:https?://\S+|\.{0,2}/?[\w@%+./\-]+)\.(?:png|jpe?g|gif|svg|webp|avif|ico|pdf|mp4|webm)(?:\?\S*)?', re.I)


def visible_string(value):
    return isinstance(value, str) and 1 < len(value) <= 5000 and bool(re.search(r'[^\W\d_]{2}', value)) \
        and not re.fullmatch(r'[\w.\-/@:#?=&%+]+\.(?:png|jpe?g|svg|webp|gif|css|js|json|woff2?)', value) \
        and not re.fullmatch(r'#[0-9a-fA-F]{3,8}|rgba?\(.*\)|\d+(?:px|rem|em|%)', value)


def scalar_span(source_lines, line, value):
    """Column range of a string scalar on its line (data files), or {} when it cannot be pinned exactly."""
    if not line or line > len(source_lines) or not isinstance(value, str):
        return {}
    text = source_lines[line - 1]
    for needle in (json.dumps(value, ensure_ascii=False)[1:-1], value):
        col = text.find(needle) if needle else -1
        if col >= 0 and text.find(needle, col + 1) < 0:
            return {'col': col, 'end_line': line, 'end_col': col + len(needle)}
    return {}


def index_data_file(file, source, data_sink, i18n, extractor_factory=None):
    """Index one data / i18n file into `data_sink` and `i18n`; returns its status ('indexed', 'invalid-json', ...).

    extractor_factory (default DataFileStringExtractorFactory()) picks the string extractor for the file suffix."""
    suffix = PurePosixPath(file).suffix.lower()
    is_i18n = bool(I18N_PATH.search(file))
    locale = LOCALE_FROM_PATH.search(file)
    locale = locale.group(1) if locale else None
    source_lines = source.splitlines()
    extractor = (extractor_factory or DataFileStringExtractorFactory()).create(suffix)
    if extractor is None:
        return 'unsupported'
    if extractor.is_gettext_catalog:
        for msgid, msgstr, line in extractor.strings(source):
            i18n.setdefault(msgid, []).append({'file': file, 'line': line, 'value': msgstr, 'locale': locale, 'pointer': None})
        return 'indexed'
    entries = extractor.strings(source)
    if entries is None:
        return 'invalid-json'
    for pointer, value, line in entries:
        if not isinstance(value, str):
            continue
        if ASSET_VALUE.fullmatch(value.strip()) and not NON_COPY_POINTER.search(pointer):
            # image/file paths in data (e.g. "image": "/img/a.png") let attribution find the data row behind a src
            data_sink.append(data_record(file, pointer, value.strip(), line or first_line(source, value), 'asset-ref'))
            continue
        if not visible_string(value) or NON_COPY_POINTER.search(pointer):
            continue
        line = line or first_line(source, value)
        record = data_record(file, pointer, value, line, 'i18n' if is_i18n else 'data', **scalar_span(source_lines, line, value))
        if is_i18n:
            tokens = [pointer_unescape(t) for t in pointer.split('/')[1:]]
            # Rails/Shopify catalogs nest under the locale code; strip it from the key.
            if tokens and re.fullmatch(r'[a-z]{2}(?:[-_][A-Za-z]{2})?', tokens[0]) and suffix in {'.yml', '.yaml'}:
                tokens = tokens[1:]
            key = '.'.join(tokens)
            record.update(i18n_key=key, locale=locale)
            i18n.setdefault(key, []).append({'file': file, 'line': line, 'value': value, 'locale': locale, 'pointer': pointer})
        data_sink.append(record)
    return 'indexed'
