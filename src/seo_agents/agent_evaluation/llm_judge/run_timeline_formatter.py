"""RunTimelineFormatter: the run log as a short text timeline that a model (or a person) can read top to bottom.

A raw run log is thousands of JSON lines; a judge given that would spend its attention on braces. The timeline keeps
what a reviewer needs to follow the agent's path, one line per thing that happened:

    [+    0.0s] run seo-pipeline open
    [+    0.0s]   pipeline_step clone ok 1s
    [+    3.1s]   pipeline_step keywords ok 41.2s
    [+    3.1s]     workflow_node keyword_research.research_loop ok 30s
    [+    3.2s]       model_call keyword_research:keyword-ideation ok 2s (test/model, tier mid, 500 in / 100 out tokens, $0.001)
    [+    5.2s]       x37 tool_call keyword_data_aggregator.enrich ok, 3.7s total
    [+    9.0s]       validation_rejected onpage:page-plan attempt 1 (small): ValueError: title too long
    [+    9.4s]       tool_call public_web_page_client.fetch ERROR 0.1s: TimeoutError: slow

Rules (all deterministic: the same run always gives the same text, so the output can be tested and compared):
    time          seconds since the agent's first event, in a fixed-width column so that the indentation after it
                  always means nesting (two spaces per level)
    collapse      consecutive identical siblings (same kind, name and status, nothing nested in them) become ONE line
                  'xN ...' with their total duration (and tokens / cost for model calls)
    messages      plain log messages are dropped; a message that looks like a warning or an error is kept
    evaluation    the evaluation's own spans and judge calls are never shown (graded_run_activity.py)
    budget        when the text is longer than `max_chars`: every failure line and every pipeline step line is kept,
                  then lines from the head and the tail alternately, and each gap says '[... N lines omitted ...]'

    TimelineLine            one output line and whether it survives the budget cut
    RunTimelineFormatter    format(run) -> str; span_text(span) / point_text(event) describe one item without the
                            time and the indentation (the error-recovery evaluator reuses them)
"""

from dataclasses import dataclass
import re

from seo_agents.agent_evaluation.agent_run_record.agent_run_record import SPAN_UNFINISHED, parse_timestamp
from seo_agents.agent_evaluation.llm_judge.graded_run_activity import GradedRunActivity
from seo_agents.shared.observability.agent_run_event import EVENT_POINT, STATUS_ERROR, PointKind, SpanKind

EMPTY_TIMELINE = '(the run log has no agent activity)'
OMISSION_MARKER = '[... {} lines omitted ...]'
LINE_CHARS = 240                 # longest timeline line
DETAIL_CHARS = 160               # longest error / feedback text inside a line
TIME_COLUMN_WIDTH = 7            # '    0.0' .. '99999.9' seconds: every line starts its text in the same column
ALWAYS_KEPT_SHARE = 0.5          # share of the budget the failure and step lines may use before they are cut too
NOTABLE_MESSAGE = re.compile(r'\b(error|errors|failed|failure|warning|exception|traceback|timeout|timed out|rejected|'
                             r'skipped|degraded|could not|cannot|unavailable)\b', re.IGNORECASE)
FAILURE_POINT_KINDS = (PointKind.VALIDATION_REJECTED, PointKind.PROVIDER_ERROR, PointKind.STEP_ERROR)
STATUS_WORDS = {STATUS_ERROR: 'ERROR', SPAN_UNFINISHED: 'UNFINISHED'}


@dataclass
class TimelineLine:
    text: str
    always_kept: bool = False     # a failure or a pipeline step: kept when the timeline is cut to the budget


@dataclass
class TimelineEntry:
    """One span or one point event, placed in the tree."""

    position: int                 # index in the run log: orders siblings
    parent_span_id: str | None
    timestamp: str
    span: object = None           # AgentRunSpan, or None for a point
    point: object = None          # AgentRunEvent of type point, or None for a span

    @property
    def span_id(self):
        return self.span.span_id if self.span else None


def format_seconds(seconds):
    """2.0 -> '2s', 0.4 -> '0.4s', 0.013 -> '0.01s'."""
    return f'{seconds:.2f}'.rstrip('0').rstrip('.') + 's'


def cut_to(text, limit):
    return text if len(text) <= limit else text[:limit - 3] + '...'


def shorten(text, limit):
    """One line of at most `limit` characters (line breaks and repeated spaces become one space)."""
    return cut_to(' '.join(str(text).split()), limit)


class RunTimelineFormatter:
    """`RunTimelineFormatter(max_chars).format(run)` -> the timeline text of an AgentRunRecord."""

    def __init__(self, max_chars=12000):
        self.max_chars = max_chars

    # ------------------------------------------------------------------ the whole timeline
    def format(self, run):
        lines = self.timeline_lines(run)
        if not lines:
            return EMPTY_TIMELINE
        return '\n'.join(self.fit_to_budget(lines))

    def timeline_lines(self, run):
        """Every line of the timeline, before the budget cut."""
        entries = self.entries(GradedRunActivity(run))
        if not entries:
            return []
        span_ids = {entry.span_id for entry in entries if entry.span_id}
        children = {}
        for entry in entries:
            parent = entry.parent_span_id if entry.parent_span_id in span_ids else None
            children.setdefault(parent, []).append(entry)
        lines = []
        self.append_lines(children.get(None, []), children, 0, parse_timestamp(entries[0].timestamp), lines)
        return lines

    def entries(self, activity):
        """The agent's spans and the point events worth showing, in log order."""
        entries = [TimelineEntry(position=span.start_sequence, parent_span_id=span.parent_span_id,
                                 timestamp=span.started_at, span=span) for span in activity.spans()]
        entries += [TimelineEntry(position=position, parent_span_id=event.parent_span_id, timestamp=event.timestamp,
                                  point=event)
                    for position, event in activity.events_in_log_order()
                    if event.event_type == EVENT_POINT and self.shows_point(event)]
        return sorted(entries, key=lambda entry: entry.position)

    @staticmethod
    def shows_point(event):
        return event.kind != PointKind.MESSAGE or bool(NOTABLE_MESSAGE.search(event.message or ''))

    def append_lines(self, siblings, children, depth, start_time, lines):
        """Write `siblings` (and, under each, its children) to `lines`, collapsing runs of identical leaves."""
        index = 0
        while index < len(siblings):
            entry = siblings[index]
            run_length = self.identical_run_length(siblings, index, children)
            prefix = self.time_prefix(entry.timestamp, start_time) + ' ' + '  ' * depth
            if run_length > 1:
                text = self.collapsed_text(siblings[index:index + run_length])
            else:
                text = self.span_text(entry.span) if entry.span else self.point_text(entry.point)
            lines.append(TimelineLine(cut_to(prefix + text, LINE_CHARS), always_kept=self.is_always_kept(entry)))
            if run_length == 1 and entry.span_id:
                self.append_lines(children.get(entry.span_id, []), children, depth + 1, start_time, lines)
            index += run_length
        return lines

    # ------------------------------------------------------------------ collapsing identical siblings
    def identical_run_length(self, siblings, start, children):
        """How many consecutive siblings from `start` are the same thing (1 = nothing to collapse)."""
        key = self.collapse_key(siblings[start], children)
        if key is None:
            return 1
        end = start + 1
        while end < len(siblings) and self.collapse_key(siblings[end], children) == key:
            end += 1
        return end - start

    @staticmethod
    def collapse_key(entry, children):
        """What makes two siblings 'identical'; None for a span with something nested in it (never collapsed)."""
        if entry.point is not None:
            # Two log messages are the same only when their text is; other points repeat per attempt.
            message = entry.point.message if entry.point.kind == PointKind.MESSAGE else None
            return ('point', entry.point.kind, entry.point.name, message)
        if children.get(entry.span_id):
            return None
        return ('span', entry.span.kind, entry.span.name, entry.span.status)

    def collapsed_text(self, entries):
        """'x37 tool_call source_index.read ok, 0.4s total' for a run of identical siblings."""
        first = entries[0]
        if first.point is not None:
            return 'x' + str(len(entries)) + ' ' + self.point_text(first.point) + ' (first of ' + str(len(entries)) + ')'
        spans = [entry.span for entry in entries]
        total_seconds = sum(span.duration_seconds or 0.0 for span in spans)
        text = (f'x{len(spans)} {first.span.kind} {first.span.name} {self.status_word(first.span)}, '
                f'{format_seconds(total_seconds)} total')
        if first.span.kind == SpanKind.MODEL_CALL:
            text += ', ' + self.token_and_cost_text(spans)
        if first.span.error:
            text += ', first error: ' + shorten(first.span.error, DETAIL_CHARS)
        return text

    # ------------------------------------------------------------------ one span / one point as text
    def span_text(self, span):
        """'tool_call public_web_page_client.fetch ERROR 0.1s: TimeoutError: slow'."""
        text = span.kind + ' ' + span.name + ' ' + self.status_word(span)
        if span.duration_seconds is not None:
            text += ' ' + format_seconds(span.duration_seconds)
        if span.kind == SpanKind.MODEL_CALL:
            text += ' (' + self.model_call_details(span) + ')'
        if span.error:
            text += ': ' + shorten(span.error, DETAIL_CHARS)
        return text

    @staticmethod
    def status_word(span):
        if span.kind == SpanKind.RUN and not span.finished:
            return 'open'     # the run span is still open while the evaluation runs inside it: not a crash
        return STATUS_WORDS.get(span.status, span.status)

    def model_call_details(self, span):
        details = [str(span.attribute('model') or 'unknown model')]
        if span.attribute('tier'):
            details.append('tier ' + str(span.attribute('tier')))
        details.append(self.token_and_cost_text([span]))
        finish_reason = span.attribute('finish_reason')
        if finish_reason and finish_reason != 'stop':
            details.append('finish_reason ' + str(finish_reason))
        return ', '.join(details)

    @staticmethod
    def token_and_cost_text(spans):
        """'500 in / 100 out tokens, $0.001' summed over the given model calls."""
        tokens_in = sum(int(span.attribute('input_tokens') or 0) for span in spans)
        tokens_out = sum(int(span.attribute('output_tokens') or 0) for span in spans)
        text = f'{tokens_in} in / {tokens_out} out tokens'
        costs = [span.attribute('cost_usd') for span in spans if isinstance(span.attribute('cost_usd'), (int, float))]
        if costs:
            text += ', $' + f'{sum(costs):.4f}'.rstrip('0').rstrip('.')
        return text

    @staticmethod
    def point_text(event):
        """'validation_rejected onpage:page-plan attempt 1 (small): ValueError: title too long'."""
        attributes = event.attributes or {}
        detail = shorten(event.message or attributes.get('feedback') or attributes.get('error') or '', DETAIL_CHARS)
        if event.kind == PointKind.MESSAGE:
            return 'message: ' + detail
        text = event.kind + ' ' + event.name
        if event.kind == PointKind.VALIDATION_REJECTED:
            text += f" attempt {attributes.get('attempt', '?')} ({attributes.get('tier', '?')})"
        elif event.kind == PointKind.PROVIDER_ERROR:
            text += f" {attributes.get('error_kind', 'error')} attempt {attributes.get('attempt', '?')}"
        elif event.kind == PointKind.TOOL_CALLS_SUPPRESSED:
            text += f" {attributes.get('suppressed_calls', '?')} more calls ran without their own log lines"
        return text + (': ' + detail if detail else '')

    @staticmethod
    def time_prefix(timestamp, start_time):
        moment = parse_timestamp(timestamp)
        if moment is None or start_time is None:
            return '[+' + '?'.rjust(TIME_COLUMN_WIDTH) + 's]'
        return '[+' + f'{(moment - start_time).total_seconds():.1f}'.rjust(TIME_COLUMN_WIDTH) + 's]'

    @staticmethod
    def is_always_kept(entry):
        if entry.point is not None:
            return entry.point.kind in FAILURE_POINT_KINDS
        span = entry.span
        crashed = not span.finished and span.kind != SpanKind.RUN
        return span.failed or crashed or span.kind == SpanKind.PIPELINE_STEP

    # ------------------------------------------------------------------ the budget
    def fit_to_budget(self, lines):
        """The line texts; when they exceed max_chars: failures and steps, then head and tail, with omission markers."""
        if sum(len(line.text) + 1 for line in lines) <= self.max_chars:
            return [line.text for line in lines]
        kept, used = set(), 0
        for index, line in enumerate(lines):
            if line.always_kept and used + len(line.text) + 1 <= self.max_chars * ALWAYS_KEPT_SHARE:
                kept.add(index)
                used += len(line.text) + 1
        # Every kept failure line can open one more gap, and every gap costs one marker line.
        budget = self.max_chars - (len(kept) + 2) * (len(OMISSION_MARKER) + 6)
        head, tail, take_head = 0, len(lines) - 1, True
        while head <= tail:
            index = head if take_head else tail
            cost = 0 if index in kept else len(lines[index].text) + 1
            if used + cost > budget:
                break
            kept.add(index)
            used += cost
            head, tail = (head + 1, tail) if take_head else (head, tail - 1)
            take_head = not take_head
        return self.kept_lines_with_omission_markers(lines, kept)

    @staticmethod
    def kept_lines_with_omission_markers(lines, kept):
        texts, omitted = [], 0
        for index, line in enumerate(lines):
            if index in kept:
                if omitted:
                    texts.append(OMISSION_MARKER.format(omitted))
                    omitted = 0
                texts.append(line.text)
            else:
                omitted += 1
        if omitted:
            texts.append(OMISSION_MARKER.format(omitted))
        return texts
