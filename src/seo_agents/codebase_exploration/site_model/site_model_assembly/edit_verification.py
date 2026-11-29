"""Edit verification: is the served value really at (or near) the file:line an EDIT cites? grounded | heuristic | failed.

    EDIT_GROUNDING_RULES_IN_PRIORITY_ORDER  the grounding ladder (EditGroundingRule over an EditGroundingCase)
    verify_edit()      classify one EDIT; may move an `add` edit from a line-1 placeholder to the real insertion point
    grounding_issue()  the failure reason for one EDIT, else None (checks a copy, never moves the edit)
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from functools import cached_property
import html
import re

from seo_agents.shared.exploration_contract.page_field_record import SITE_MODEL_EDIT_KINDS
from seo_agents.shared.workflow_support.ordered_rule_chain import first_matching_rule

VERIFIABLE_EDIT_KINDS = frozenset(SITE_MODEL_EDIT_KINDS)


TITLE_SEPARATORS = re.compile(r'\s+[|\-\u2013\u2014\u00b7:\u2022]\s+')
PLACEHOLDER_VIA = re.compile(r'no source location matched|no literal source', re.I)
CATALOG_PATH = re.compile(r'(?:^|/)(?:locales?|i18n|lang|langs|translations?|messages|intl)(?:/|$)|\.(?:po|pot|xliff|xlf|arb)$', re.I)


def _window(lines, line, before=3, after=3):
    return casefolded_unescaped_text(' '.join(lines[max(0, line - 1 - before):line + after]))


def _value_parts(value):
    """A served value and the page-specific parts a title template may have decorated."""
    text = casefolded_unescaped_text(value)
    parts = [text[:60]]
    parts += [casefolded_unescaped_text(p)[:60] for p in TITLE_SEPARATORS.split(str(value)) if len(p.strip()) >= 3]
    return [p for p in parts if p]


def _locate(lines, needle):
    """1-based line numbers whose text contains needle (normalised)."""
    return [i + 1 for i, text in enumerate(lines) if needle and needle in casefolded_unescaped_text(text)]


class EditGroundingCase:
    """One EDIT being verified: the captured files, the edit, the served value and the derived kind / file / lines.

    `lines` and `line` are read only by rules that run after the file is known to be captured."""

    def __init__(self, files, edit, value):
        self.files, self.edit, self.value = files, edit, value
        self.kind = edit.get('kind')
        self.file = edit.get('file')

    @cached_property
    def lines(self):
        """The cited file's lines (only read once the file is known to be captured)."""
        return self.files[self.file].splitlines()

    @property
    def line(self):
        """The cited 1-based line (may be missing or not an int)."""
        return self.edit.get('line')


@dataclass(frozen=True)
class EditGroundingRule:
    """One step of the grounding ladder: matches(case) -> truthy when this rule decides; outcome(case) -> (state, reason)."""

    name: str
    matches: Callable[[EditGroundingCase], object]
    outcome: Callable[[EditGroundingCase], tuple]


# The grounding ladder, first matching rule wins (no match -> the value near the line, _verify_value_near_line).
EDIT_GROUNDING_RULES_IN_PRIORITY_ORDER = (
    EditGroundingRule('unknown edit kind', matches=lambda case: case.kind not in VERIFIABLE_EDIT_KINDS,
                      outcome=lambda case: ('failed', 'unknown edit kind')),
    # platform/admin data: nothing in the repo to check
    EditGroundingRule('CMS edit in an uncaptured file', matches=lambda case: case.file not in case.files and case.kind == 'cms',
                      outcome=lambda case: ('heuristic', None)),
    EditGroundingRule('edit file not captured', matches=lambda case: case.file not in case.files,
                      outcome=lambda case: ('failed', 'edit file not captured')),
    EditGroundingRule('add edit: insertion point', matches=lambda case: case.kind == 'add',
                      outcome=lambda case: _verify_insertion_point(case.lines, case.line, case.edit)),
    EditGroundingRule('edit line out of range',
                      matches=lambda case: not isinstance(case.line, int) or not 1 <= case.line <= max(1, len(case.lines)),
                      outcome=lambda case: ('failed', 'edit line out of range')),
    # value is assembled from several data fields
    EditGroundingRule('composed value', matches=lambda case: case.edit.get('composed_from'),
                      outcome=lambda case: ('heuristic', None)),
    EditGroundingRule('computed / CMS location', matches=lambda case: case.kind in {'computed', 'cms'},
                      outcome=lambda case: _verify_computed_location(case.lines, case.line, case.edit, case.value)),
    EditGroundingRule('no served value', matches=lambda case: case.value in (None, ''),
                      outcome=lambda case: ('heuristic', None)),
)


def verify_edit(files, edit, value):
    """Classify one EDIT: ('grounded'|'heuristic'|'failed', reason|None).

    grounded  the value (or the insertion anchor) was found at/near the cited line;
    heuristic the location is plausible but cannot be value-checked (computed logic, CMS, catalog lookup);
    failed    the pointer is a placeholder (line 1 fallback, template call site) or the value is absent.
    May move an `add` edit from a line-1 placeholder to the real insertion point.

    No edit -> (None, None). Otherwise EDIT_GROUNDING_RULES_IN_PRIORITY_ORDER, in order: kind and file checks -> an
    `add` edit (_verify_insertion_point) -> line range -> composed value -> computed / CMS location
    (_verify_computed_location) -> no value; no rule matches -> the value near the line (_verify_value_near_line).
    """
    if not edit:
        return None, None
    case = EditGroundingCase(files, edit, value)
    rule = first_matching_rule(EDIT_GROUNDING_RULES_IN_PRIORITY_ORDER, case)
    if rule is not None:
        return rule.outcome(case)
    return _verify_value_near_line(files, case.file, case.lines, case.line, edit, case.kind, value)


def _verify_insertion_point(lines, line, edit):
    """An `add` edit: ground it at its anchor (cited line, tag, literal text) or before </head>; may move edit['line']."""
    anchor = str(edit.get('anchor') or '')
    if isinstance(line, int) and 1 <= line <= len(lines) and anchor and anchor.lower() in lines[line - 1].lower():
        return 'grounded', None  # the source lens already pointed at the anchor itself
    if re.fullmatch(r'</?[A-Za-z][\w:-]*\s*/?>', anchor):  # tag anchor such as </head> or <main>
        tag_hits = [i + 1 for i, text in enumerate(lines) if anchor.lower().rstrip('>') in text.lower()]
        if tag_hits:
            edit['line'] = tag_hits[0]
            return 'grounded', None
    literal = re.sub(r'\s*\(.*$|\s*/.*$', '', anchor).strip()
    hits = _locate(lines, casefolded_unescaped_text(literal)) if len(literal) >= 3 and not literal.startswith('<') else []
    if hits:
        edit['line'] = hits[0]
        return 'grounded', None
    head_close = [i + 1 for i, text in enumerate(lines) if '</head>' in text.lower()]
    if head_close:
        edit['line'] = head_close[0]
        edit.setdefault('insert', 'before </head>')
        return 'grounded', None
    return 'heuristic', 'insertion point not located in file; anchor is a recipe, not a location'


def _verify_computed_location(lines, line, edit, value):
    """A computed / CMS edit: failed when it is a placeholder (no-match via, or line 1 without evidence), else heuristic."""
    if PLACEHOLDER_VIA.search(str(edit.get('via') or '')):
        return 'failed', 'placeholder location: no source matched the served value'
    if line == 1 and value not in (None, '') and not any(p in _window(lines, 1, 0, 0) for p in _value_parts(value)) \
            and not edit.get('template') and not edit.get('pointer'):
        return 'failed', 'placeholder location (line 1) without evidence'
    return 'heuristic', None


def _verify_value_near_line(files, file, lines, line, edit, kind, value):
    """A literal / data / i18n / prop edit: the value (or a title-template part) near the line, or in a catalog."""
    parts = _value_parts(value)
    window = _window(lines, line)
    if parts and parts[0] in window:
        return 'grounded', None
    if edit.get('via') and any(p in window for p in parts[1:]):
        return 'grounded', None  # title template decorates the page-specific part
    if edit.get('i18n_key'):
        catalogs = [f for f in files if CATALOG_PATH.search(f)]
        if any(parts[0] in casefolded_unescaped_text(files[f]) for f in catalogs) or any(p in casefolded_unescaped_text(files[file]) for p in parts):
            return 'heuristic', None
        return 'failed', 'translation value not found in any catalog'
    if kind == 'prop' and any(p in window for p in parts[1:]):
        return 'heuristic', None
    return 'failed', 'value not found near cited line'


def grounding_issue(files, edit, value):
    """Back-compatible: problem string when the edit fails verification, else None."""
    state, reason = verify_edit(files, dict(edit) if edit else edit, value)
    return reason if state == 'failed' else None


def casefolded_unescaped_text(value):
    """HTML-unescaped, whitespace-collapsed, casefolded str(value) (None -> 'none')."""
    return ' '.join(html.unescape(str(value)).split()).casefold()
