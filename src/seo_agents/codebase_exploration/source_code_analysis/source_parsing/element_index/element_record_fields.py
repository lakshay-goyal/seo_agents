"""Shared fields of one element record: IDs, spans, text normalisation, expression facts and the per-file limits.

Every parser in this package (markup, JSX/TSX, Markdown) builds its records with these helpers, so a record looks
the same whatever the source language. Line / column positions come from LineMap (line_map.py); the record's section
and heading level from element_section_and_heading_inference.py.
"""

from __future__ import annotations

import hashlib
import re


MAX_ELEMENTS_PER_FILE = 6000
MAX_TEXT = 1500


STRING_IN_EXPR = re.compile(r'''(["'])((?:\\.|(?!\1).){1,300})\1''')
I18N_CALL = re.compile(r'''(?:\$?\bt|\bi18n\.t|\btranslate|\b__|\b_e|\besc_html__|\besc_html_e|\besc_attr__|\besc_attr_e|\b_x|\b_n|\bgettext|\b_|\btrans|\b@lang|\bintl\.formatMessage|\bformatMessage|\b\$t)\s*\(\s*(["'`])([^"'`]{1,200})\1''')
LIQUID_T = re.compile(r'''(["'])([\w.\-]+)\1\s*\|\s*t\b''')
TEMPLATE_TRANS = re.compile(r'''\{%-?\s*(?:trans|translate|blocktrans|_)\s+(["'])(.{1,200}?)\1|(["'])([^"']{1,200})\3\s*\|\s*(?:trans|translate|i18n)\b''')


def element_id(file, line, col, tag):
    """Provisional positional ID; `anchor_ids` replaces it with a content-anchored one per file."""
    return 'e_' + hashlib.sha1(f'{file}:{line}:{col}:{tag}'.encode()).hexdigest()[:12]


def span(lines, start, end):
    """{line, col, end_line, end_col} for a [start, end) character range (cols 0-based, end exclusive)."""
    line, col = lines.position(start)
    end_line, end_col = lines.position(max(start, end))
    return {'line': line, 'col': col, 'end_line': end_line, 'end_col': end_col}


def contiguous_text(source, segments):
    """True when every gap between consecutive text segments is whitespace (one editable source range)."""
    for (_, prev_end, _), (start, _, _) in zip(segments, segments[1:]):
        if source[prev_end:start].strip():
            return False
    return True


def norm_text(value):
    return ' '.join(str(value).split())


def expression_facts(source):
    """Small, deterministic facts about a template/JS expression."""
    info = {'expr': source[:400]}
    keys = [m.group(2) for m in I18N_CALL.finditer(source)] + [m.group(2) for m in LIQUID_T.finditer(source)] + \
        [m.group(2) or m.group(4) for m in TEMPLATE_TRANS.finditer(source)]
    if keys:
        info['i18n_keys'] = keys[:4]
    strings = [m.group(2) for m in STRING_IN_EXPR.finditer(source) if re.search(r'[^\W\d_]', m.group(2))]
    if strings:
        info['strings'] = strings[:6]
    fragments = [norm_text(piece) for template in re.findall(r'`([^`]*)`', source)
                 for piece in re.split(r'\$\{[^}]*\}', template) if norm_text(piece)]
    if fragments:
        info['fragments'] = fragments[:6]  # literal pieces of a template string: `${title} interface screenshot`
    refs = re.findall(r'\b[A-Za-z_$][\w$]*(?:\??\.[A-Za-z_$][\w$]*)+|\b[A-Za-z_$][\w$]*(?=\s*[}|)])', source)
    if refs:
        info['refs'] = sorted({r.replace('?.', '.').rsplit('.', 1)[-1] for r in refs})[:8]  # last property names: role, company
    return info
