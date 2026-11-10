"""Small functions and one counter class the report-output evaluators share.

Reports are written by code that may have crashed half way, so nothing here trusts a file: every reader returns the
value together with a plain-words problem (or None), and the shape helpers turn a wrong type into an empty value. An
evaluator can therefore walk any report without an isinstance() check on every line, and an odd file becomes a
finding, never a crash.

Does this evaluator apply to the run
    stage_output_not_evaluable_reason(run, step, folder)   why the output of one pipeline step cannot be judged
                                                           (no reports, the step failed or never ran), or None
    agent_pipeline_steps(run), recorded_step_error(run, step), run_time_window(run)

Reading reports (size-capped, never raising)
    read_json_object(run, relative_path)    (dict, None) or (None, 'why it is not a readable JSON object')
    read_report_text(run, relative_path)    (text, None) or (None, why); text is cut at max_bytes
    read_csv_rows(run, relative_path)       (list of row dicts, column names, None) or ([], [], why)
    load_report_bundle(run)                 (bundle dict, None) or (None, why): the step-7 bundle JSON

Shapes
    as_dict(value), as_list(value), text_of(value), number_or_none(value), strings_inside(value)

Text
    normalised_keyword(text), host_of(url), is_absolute_http_url(url), short_text(value, limit), counted(count, noun)
    number_out_of_range(value, low, high), range_text(low, high)

CheckTally: counts the items an evaluator checked and keeps one finding per item that did not hold; its score is
the share of items that held.
"""

import csv
import io
import json
from pathlib import Path
import re
from urllib.parse import urlsplit

from seo_agents.agent_evaluation.agent_run_record.agent_run_record import parse_timestamp
from seo_agents.agent_evaluation.evaluation_domain_models import (SEVERITY_CRITICAL, SEVERITY_INFO, SEVERITY_WARNING,
                                                                  EvaluationFinding)

EVALUATE_STEP_NAME = 'evaluate'             # the step that runs the evaluators: never part of what is judged
MAX_PARSED_REPORT_BYTES = 25_000_000        # a larger JSON / CSV report is reported as a finding, not parsed
MAX_TEXT_REPORT_BYTES = 2_000_000           # text scans (the leak scan) read at most this much of each file
MAX_BUNDLE_BYTES = 100_000_000              # the bundle holds every committed report; larger is reported, not parsed
MAX_FINDINGS_PER_EVALUATOR = 25             # the report stays readable; the rest is counted in `details`
NO_REPORTS_REASON = 'the reports folder (seo_reports/) is not available for this run'


# ---------------------------------------------------------------------- does this evaluator apply to the run
def agent_pipeline_steps(run):
    """The pipeline step spans of the agent (the 'evaluate' step judges the run, it is not part of it)."""
    return [step for step in run.pipeline_steps() if step.name != EVALUATE_STEP_NAME]


def recorded_step_error(run, step_name):
    """The error an optional step recorded in SeoPipelineState.errors ('keywords: ValueError: message'), or None."""
    for error in run.pipeline_errors:
        if error.partition(':')[0].strip() == step_name:
            return error
    return None


def stage_output_not_evaluable_reason(run, step_name, output_folder):
    """Why the reports of one pipeline step cannot be judged, or None when they must be.

    The rule that matters: a step that REPORTS SUCCESS is always judged, even when its folder is missing. An empty
    output after a 'successful' step is the silent failure these evaluators exist to catch. A step that failed, never
    finished or never started is skipped here, because the trajectory evaluators already report it."""
    if run.reports_dir is None or not run.reports_dir.is_dir():
        return NO_REPORTS_REASON
    step = run.pipeline_step(step_name)
    error = recorded_step_error(run, step_name)
    if step is not None and not step.finished:
        return "pipeline step '" + step_name + "' never finished (the trajectory evaluators report it)"
    if error or (step is not None and not step.succeeded):
        why = error or step.error or 'status ' + str(step.status)
        return ("pipeline step '" + step_name + "' did not succeed (the trajectory evaluators report it): "
                + short_text(why, 160))
    if step is not None:
        return None
    if agent_pipeline_steps(run):
        return "pipeline step '" + step_name + "' never started"
    if not (run.reports_dir / output_folder).exists():
        return ("the run log has no '" + step_name + "' step and there is no " + output_folder + '/ folder: this stage was '
                'not part of the run')
    return None


def run_time_window(run):
    """(first, last) event time of the run log as timezone-aware datetimes, or None when the log has no usable,
    timezone-aware timestamps. Used to tell what happened DURING the run from what was already in a report."""
    moments = [moment for moment in (parse_timestamp(event.timestamp) for event in run.events)
               if moment is not None and moment.tzinfo is not None]
    return (min(moments), max(moments)) if moments else None


# ---------------------------------------------------------------------- reading reports
def read_json_object(run, relative_path):
    """(dict, None) when the report is a readable JSON object, else (None, why)."""
    path = run.report_path(relative_path)
    if path is None or not path.is_file():
        return None, 'file not found'
    size = path.stat().st_size
    if size == 0:
        return None, 'file is empty (0 bytes)'
    if size > MAX_PARSED_REPORT_BYTES:
        return None, 'file is ' + str(size) + ' bytes, larger than the ' + str(MAX_PARSED_REPORT_BYTES) + ' byte limit'
    try:
        data = run.read_report_json(relative_path)
    except RecursionError:   # JSON nested thousands of levels deep: the parser gives up, the report is unusable
        return None, 'JSON is nested too deeply to parse'
    if data is None:
        return None, 'not valid JSON (' + str(run.report_read_errors.get(relative_path, 'unreadable')) + ')'
    if not isinstance(data, dict):
        return None, 'expected a JSON object, found ' + type(data).__name__
    return data, None


def read_report_text(run, relative_path, max_bytes=MAX_TEXT_REPORT_BYTES):
    """(text, None) for the first `max_bytes` of a report under seo_reports/ (undecodable bytes are replaced, so
    a binary file still gives text to scan), else (None, why)."""
    path = run.report_path(relative_path)
    if path is None or not path.is_file():
        return None, 'file not found'
    try:
        with open(path, 'rb') as stream:
            return stream.read(max_bytes).decode('utf-8', errors='replace'), None
    except OSError as error:
        return None, type(error).__name__


def read_csv_rows(run, relative_path):
    """(rows as dicts, column names, None), or ([], [], why) when the CSV is missing, empty, too large or unreadable.
    The whole file is read (a cut-off CSV would look like missing rows), up to MAX_PARSED_REPORT_BYTES."""
    path = run.report_path(relative_path)
    if path is not None and path.is_file() and path.stat().st_size > MAX_PARSED_REPORT_BYTES:
        return [], [], 'file is larger than the ' + str(MAX_PARSED_REPORT_BYTES) + ' byte limit'
    text, problem = read_report_text(run, relative_path, MAX_PARSED_REPORT_BYTES)
    if problem:
        return [], [], problem
    try:
        reader = csv.DictReader(io.StringIO(text))
        rows = [row for row in reader]
    except csv.Error as error:
        return [], [], 'not a readable CSV (' + type(error).__name__ + ')'
    columns = list(reader.fieldnames or [])
    if not columns:
        return [], [], 'the CSV has no header row'
    return rows, columns, None


def load_report_bundle(run):
    """(bundle dict, None) for the step-7 bundle JSON named by pipeline_state['bundle_path'], else (None, why).

    The bundle is written outside seo_reports/ (report_publishing/report_bundle_writer.py BUNDLE_DIR), so it is the
    one file read by its absolute path instead of through AgentRunRecord."""
    bundle_path = run.pipeline_state.get('bundle_path')
    if not bundle_path or not isinstance(bundle_path, str):
        return None, 'the pipeline state has no bundle_path'
    path = Path(bundle_path)
    if not path.is_file():
        return None, 'the bundle file is not reachable from here (' + path.name + ')'
    if path.stat().st_size > MAX_BUNDLE_BYTES:
        return None, 'the bundle file is larger than ' + str(MAX_BUNDLE_BYTES) + ' bytes: too large to check'
    try:
        bundle = json.loads(path.read_text(encoding='utf-8'))
    except (OSError, ValueError, RecursionError) as error:
        return None, 'the bundle is not valid JSON (' + type(error).__name__ + ')'
    if not isinstance(bundle, dict):
        return None, 'the bundle is not a JSON object'
    return bundle, None


# ---------------------------------------------------------------------- shapes
def as_dict(value):
    return value if isinstance(value, dict) else {}


def as_list(value):
    return value if isinstance(value, list) else []


def text_of(value):
    """The stripped string, or '' for anything that is not a string."""
    return value.strip() if isinstance(value, str) else ''


def number_or_none(value):
    """float for an int / float / numeric string; None for anything else (bool, '', text, nan)."""
    if isinstance(value, bool):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if number == number else None


def strings_inside(value):
    """Every string in a JSON-like value (dict values and list items; dict keys are not text a reader sees).
    Walked with a list instead of recursion, so a deeply nested value cannot exhaust the stack."""
    pending, found = [value], []
    while pending:
        item = pending.pop()
        if isinstance(item, str):
            found.append(item)
        elif isinstance(item, dict):
            pending.extend(item.values())
        elif isinstance(item, list):
            pending.extend(item)
    return found


# ---------------------------------------------------------------------- text
def normalised_keyword(text):
    """Lowercase, trimmed, single-spaced: the identity of a keyword in the keyword stage
    (keyword_research/keyword_text_normalization.py normalize)."""
    return re.sub(r'\s+', ' ', text_of(text)).lower()


def host_of(url):
    """'example.com' for 'https://www.example.com/pricing' or 'www.example.com'; '' when there is no host."""
    text = text_of(url)
    if not text:
        return ''
    try:
        host = urlsplit(text if '://' in text else 'https://' + text).hostname or ''
    except ValueError:
        return ''
    return host.lower().removeprefix('www.')


def is_absolute_http_url(url):
    text = text_of(url)
    try:
        parts = urlsplit(text)
    except ValueError:
        return False
    return parts.scheme in ('http', 'https') and bool(parts.hostname)


def short_text(value, limit=200):
    text = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False, default=str)
    return text if len(text) <= limit else text[:limit - 1] + '…'


IRREGULAR_PLURALS = {'entry': 'entries', 'opportunity': 'opportunities'}


def counted(count, noun):
    """'1 page' / '3 pages' / '2 ledger entries' (the last word of `noun` is made plural)."""
    if count == 1:
        return '1 ' + noun
    head, _, last = noun.rpartition(' ')
    return str(count) + ' ' + (head + ' ' if head else '') + IRREGULAR_PLURALS.get(last, last + 's')


def number_out_of_range(value, low, high):
    """True when `value` is a number below `low` or above `high` (None = no bound on that side)."""
    number = number_or_none(value)
    if number is None:
        return False
    return (low is not None and number < low) or (high is not None and number > high)


def range_text(low, high):
    """'0..100', or '0..∞' when there is no upper bound."""
    return str(low) + '..' + ('∞' if high is None else str(high))


# ---------------------------------------------------------------------- counting what held
class CheckTally:
    """Counts the items an evaluator checked; keeps a finding (and its suggestion) for each one that did not hold.

        tally = CheckTally()
        tally.check(len(title) <= 60, 'title is longer than 60 characters', evidence={'page': '/'})
        tally.score        share of checked items that held (1.0 when nothing was checked)
        tally.findings     at most MAX_FINDINGS_PER_EVALUATOR EvaluationFinding objects
    """

    def __init__(self, max_findings=MAX_FINDINGS_PER_EVALUATOR):
        self.max_findings = max_findings
        self.checked = 0
        self.failed = 0
        self.critical = 0
        self.findings = []
        self.findings_not_listed = 0
        self.suggestions = []

    def check(self, holds, message, *, evidence=None, severity=SEVERITY_WARNING, suggestion=None):
        """Count one item. When it does not hold, record `message` as a finding. Returns whether it held."""
        self.checked += 1
        if not holds:
            self.failed += 1
            self.critical += 1 if severity == SEVERITY_CRITICAL else 0
            self.add_finding(message, evidence, severity, suggestion)
        return bool(holds)

    def note(self, message, *, evidence=None, suggestion=None):
        """An observation worth reading that is not a failed item (not counted in the score)."""
        self.add_finding(message, evidence, SEVERITY_INFO, suggestion)

    def add_finding(self, message, evidence, severity, suggestion):
        if suggestion and suggestion not in self.suggestions:
            self.suggestions.append(suggestion)
        if len(self.findings) >= self.max_findings:
            self.findings_not_listed += 1
            return
        self.findings.append(EvaluationFinding(message=message, severity=severity, evidence=evidence,
                                               suggestion=suggestion))

    @property
    def held(self):
        return self.checked - self.failed

    @property
    def score(self):
        return 1.0 if self.checked == 0 else self.held / self.checked

    def counts(self):
        """The numbers behind the score, for EvaluationResult.details."""
        return {'items_checked': self.checked, 'items_failed': self.failed,
                'findings_not_listed': self.findings_not_listed}

