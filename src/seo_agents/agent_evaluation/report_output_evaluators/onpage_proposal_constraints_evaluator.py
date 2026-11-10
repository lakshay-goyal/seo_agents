"""OnpageProposalConstraintsEvaluator: do the proposed values respect the hard limits a program can verify?

A model writes many of the on-page proposals. Whether a title is *good* needs a judge (llm_judge_evaluators/), but
some rules are exact, and breaking one makes a proposal wrong whatever it says:

    title length          TITLE_CHARS, meta description DESCRIPTION_CHARS, H1 H1_CHARS: the limits the stage's own
                          validators use (seo_optimization/content_validation/content_policy.py PAGE_CONTENT_LIMITS)
    one H1                at most one `headings.h1` proposal per page (two would give the page two main headings)
    canonical             an absolute http(s) URL on the site's own host
    JSON-LD               an object (or a JSON string) with `@context`, whose nodes (itself, or the items of `@graph`)
                          each have an `@type`
    no placeholder text   'lorem ipsum', TODO / TBD, '{{name}}', 'INSERT ... HERE', '[brand]'-style brackets
    no model leftovers    markdown code fences, 'As an AI ...', 'Here is the rewritten ...'

'[VERIFY: ...]' is NOT a placeholder leak: the checks write it on purpose for facts only the owner knows, and such a
proposal has status needs_input. Placeholder and leftover scans read only reader-facing fields (titles, headings,
copy, alt text, anchors, social tags); technical values may legitimately contain braces (JSX expressions).

One item is counted per rule per proposal it applies to; the score is the share that hold. Skipped when there are no
on-page proposals at all (onpage_report_integrity reports a missing folder).
"""

import json
import re

from seo_agents.agent_evaluation.report_output_evaluators.base_report_output_evaluator import ReportOutputEvaluator
from seo_agents.agent_evaluation.report_output_evaluators.report_content_readers import (onpage_page_records,
                                                                                         page_changes, site_host)
from seo_agents.agent_evaluation.report_output_evaluators.report_evaluator_helpers import (CheckTally, as_dict, as_list,
                                                                                           counted, host_of,
                                                                                           is_absolute_http_url,
                                                                                           short_text, strings_inside,
                                                                                           text_of)
from seo_agents.agent_evaluation.report_output_evaluators.report_file_locations import (DESCRIPTION_CHARS,
                                                                                        FIELD_CANONICAL,
                                                                                        FIELD_DESCRIPTION, FIELD_H1,
                                                                                        FIELD_JSON_LD, FIELD_TITLE,
                                                                                        H1_CHARS, ONPAGE_FOLDER,
                                                                                        OWNER_INPUT_MARKER,
                                                                                        READER_FACING_FIELD_PREFIXES,
                                                                                        STEP_ONPAGE, TITLE_CHARS)

LENGTH_LIMITS_BY_FIELD = {FIELD_TITLE: TITLE_CHARS, FIELD_DESCRIPTION: DESCRIPTION_CHARS, FIELD_H1: H1_CHARS}
PLACEHOLDER_PATTERNS = (
    ('lorem ipsum filler', re.compile(r'(?i)\blorem ipsum\b')),
    ('TODO / TBD marker', re.compile(r'\b(?:TODO|TBD|FIXME)\b')),
    ('unfilled {{template}} variable', re.compile(r'\{\{\s*[\w .-]+\s*\}\}')),
    ('INSERT ... HERE marker', re.compile(r'\bINSERT\b[^.\n]{0,40}\bHERE\b|\[INSERT\b')),
    ('[bracket] placeholder', re.compile(r'\[(?!VERIFY:)[A-Za-z][A-Za-z _-]{1,30}\](?!\()')),   # not a [markdown](link)
)
MODEL_LEFTOVER_PATTERNS = (
    ('markdown code fence', re.compile(r'```')),
    ('"As an AI" disclaimer', re.compile(r'(?i)\bas an ai\b|\bas a (?:large )?language model\b')),
    ('model preamble', re.compile(r'(?i)^\s*(?:sure[,!]|certainly[,!]|here(?: is|\'s) the (?:rewritten|updated|revised))')),
)
FIX_SUGGESTION = ('The stage validators should have rejected this value before it was written. Find the check named in '
                  'the finding and make its validator enforce the rule (content_validation/), so the model is asked '
                  'again instead of the proposal reaching the reviewer.')


class OnpageProposalConstraintsEvaluator(ReportOutputEvaluator):
    name = 'onpage_proposal_constraints'
    stage = STEP_ONPAGE
    pipeline_step = STEP_ONPAGE
    output_folder = ONPAGE_FOLDER
    how_to_fix = FIX_SUGGESTION
    description = ('Proposed values respect the verifiable SEO limits: title / description / H1 lengths, one H1, an '
                   'absolute same-host canonical, parseable JSON-LD with @context and @type, no placeholders or model '
                   'leftovers in reader-facing text.')

    def not_applicable_reason(self, run):
        reason = super().not_applicable_reason(run)
        if reason:
            return reason
        if not any(page_changes(record) for _, record in onpage_page_records(run)):
            return 'there are no on-page proposals to check (onpage_report_integrity reports a missing or empty folder)'
        return None

    def evaluate(self, run):
        tally = CheckTally()
        own_host = site_host(run)
        proposals = 0
        for relative_path, record in onpage_page_records(run):
            page = text_of(record.get('url')) or relative_path
            changes = page_changes(record)
            proposals += len(changes)
            self.check_single_h1(tally, page, changes)
            for change in changes:
                self.check_proposal(tally, page, change, own_host or host_of(record.get('absolute_url')))
        return self.verdict(
            tally, details={'proposals': proposals, 'site_host': own_host},
            passed_summary=(counted(tally.checked, 'constraint') + ' checked over ' + counted(proposals, 'proposal')
                            + ': all hold'),
            failed_summary=(counted(tally.failed, 'constraint') + ' of ' + str(tally.checked) + ' broken over '
                            + counted(proposals, 'proposal')))

    def check_proposal(self, tally, page, change, own_host):
        field, value = text_of(change.get('field')), change.get('value')
        where = {'page': page, 'id': change.get('id'), 'field': field, 'check': change.get('check')}
        if field in LENGTH_LIMITS_BY_FIELD and isinstance(value, str) and OWNER_INPUT_MARKER not in value:
            low, high = LENGTH_LIMITS_BY_FIELD[field]
            tally.check(low <= len(value) <= high, field + ' on ' + page + ' is ' + str(len(value)) + ' characters, allowed '
                        + str(low) + '..' + str(high), evidence={**where, 'value': short_text(value, 160)})
        if field == FIELD_CANONICAL and isinstance(value, str) and OWNER_INPUT_MARKER not in value:
            self.check_canonical(tally, page, value, own_host, where)
        if field == FIELD_JSON_LD and value is not None:
            problem = self.json_ld_problem(value)
            tally.check(problem is None, 'JSON-LD proposed for ' + page + ' is not valid: ' + str(problem),
                        evidence={**where, 'value': short_text(value, 160)})
        if field.startswith(READER_FACING_FIELD_PREFIXES) and not field.endswith('_template'):
            self.check_reader_facing_text(tally, page, value, where)

    @staticmethod
    def check_single_h1(tally, page, changes):
        h1_proposals = [change.get('id') for change in changes if change.get('field') == FIELD_H1]
        if h1_proposals:
            tally.check(len(h1_proposals) == 1, counted(len(h1_proposals), 'H1 proposal') + ' for ' + page
                        + ': a page has exactly one H1', evidence={'page': page, 'ids': h1_proposals})

    @staticmethod
    def check_canonical(tally, page, value, own_host, where):
        if not tally.check(is_absolute_http_url(value), 'canonical proposed for ' + page + ' is not an absolute URL: '
                           + short_text(value, 120), evidence={**where, 'value': short_text(value, 160)}):
            return
        if own_host:
            tally.check(host_of(value) == own_host, 'canonical proposed for ' + page + ' points to another host: '
                        + host_of(value) + ' (the site is ' + own_host + ')',
                        evidence={**where, 'value': short_text(value, 160), 'site_host': own_host})

    @staticmethod
    def json_ld_problem(value):
        """None when `value` is a JSON-LD object with @context and an @type on every node, else what is wrong."""
        if isinstance(value, str):
            try:
                value = json.loads(value)
            except (ValueError, RecursionError):
                return 'the value is a string that does not parse as JSON'
        blocks = value if isinstance(value, list) else [value]
        for block in blocks:
            if not isinstance(block, dict):
                return 'a JSON-LD block is not an object'
            if not block.get('@context'):
                return 'a JSON-LD block has no @context'
            nodes = as_list(block.get('@graph')) if '@graph' in block else [block]
            if not nodes:
                return '@graph is empty'
            if any(not as_dict(node).get('@type') for node in nodes):
                return 'a JSON-LD node has no @type'
        return None

    @staticmethod
    def check_reader_facing_text(tally, page, value, where):
        """Two items per reader-facing proposal: no placeholder text, no model leftovers."""
        texts = strings_inside(value)
        if not texts:
            return
        for label, patterns in (('placeholder text', PLACEHOLDER_PATTERNS), ('model leftover', MODEL_LEFTOVER_PATTERNS)):
            found = next(((name, text) for text in texts for name, pattern in patterns if pattern.search(text)), None)
            tally.check(found is None, label + ' in ' + where['field'] + ' on ' + page + ': ' + (found[0] if found else ''),
                        evidence={**where, 'kind': found[0] if found else None,
                                  'excerpt': short_text(found[1], 160) if found else None})
