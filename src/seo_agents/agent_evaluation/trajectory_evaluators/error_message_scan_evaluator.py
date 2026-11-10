"""ErrorMessageScanEvaluator: what did the agent print about problems it survived?

Much of what goes wrong in an agent run is caught, printed as one log line and forgotten: 'WARNING: render runtime
step failed', 'keyword providers: cache write failed', 'ValueError: ...'. No span fails, the run ends green. This
evaluator reads the `message` points (every step_logger line) and collects the lines that look like a problem, so the
human and the LLM judge see them in one place.

A line is suspicious when, after removing harmless phrases, it matches one of SUSPICIOUS_PATTERNS:
    traceback    'Traceback (most recent call last)'   an exception nobody handled: critical, always fails
    warning      'WARNING'
    exception    'SomethingError: ...' / 'SomethingException: ...'
    failure      'failed', 'failure', 'error:', 'could not', 'unavailable', 'timed out'

Harmless, and removed before matching (HARMLESS_PHRASES): counts of zero ('0 failed', 'errors: 0', 'no errors').
Ignored entirely (IGNORED_LINE_PREFIXES): lines that only repeat something already counted, i.e. the end-of-run
'step failed (run continued): ...' recap of errors logged when they happened, and the 'model call: {...}' usage line.

Identical lines are counted once. Score = 1 - 0.1 per distinct suspicious line; the evaluator passes down to 0.7
(three distinct warnings are tolerated), and never when a traceback was printed.
"""

from collections import Counter
import re

from seo_agents.agent_evaluation.evaluation_domain_models import (SEVERITY_CRITICAL, SEVERITY_WARNING,
                                                                  EvaluationCategory)
from seo_agents.agent_evaluation.evaluation_framework.base_evaluator import BaseEvaluator
from seo_agents.agent_evaluation.trajectory_evaluators.evaluator_helpers import agent_point_events, counted, short_text
from seo_agents.shared.observability.agent_run_event import PointKind

TRACEBACK = 'traceback'
SUSPICIOUS_PATTERNS = (
    (TRACEBACK, re.compile(r'Traceback \(most recent call last\)')),
    ('warning', re.compile(r'\bWARNING\b')),
    ('exception', re.compile(r'\b[A-Z][A-Za-z]*(?:Error|Exception)\b: ')),
    ('failure', re.compile(r'(?i)\b(?:failed|failure|error:|could not|unavailable|timed out)')),
)
HARMLESS_PHRASES = (
    re.compile(r'(?i)\b(?:0|no|zero|without)\s+(?:failed|failures?|errors?|warnings?)\b'),
    re.compile(r'(?i)\b(?:failed|failures?|errors?|warnings?)\s*[:=]\s*0\b'),
)
IGNORED_LINE_PREFIXES = ('step failed (run continued): ', 'model call: ')

SCORE_PENALTY_PER_LINE = 0.1
FINDINGS_SHOWN = 20


class ErrorMessageScanEvaluator(BaseEvaluator):
    name = 'error_message_scan'
    category = EvaluationCategory.TRAJECTORY
    description = ('The log lines the agent printed hold no unhandled traceback and at most three distinct warning or '
                   'failure lines.')
    pass_threshold = 0.7

    def not_applicable_reason(self, run):
        return None if agent_point_events(run, PointKind.MESSAGE) else 'the run log has no message lines'

    def evaluate(self, run):
        messages = agent_point_events(run, PointKind.MESSAGE)
        occurrences = Counter()     # (pattern name, line, stage) -> how many times it was printed
        for event in messages:
            pattern_name = self.suspicious_pattern_of(event.message or '')
            if pattern_name:
                occurrences[(pattern_name, short_text(event.message, 300), event.stage)] += 1
        tracebacks = sum(1 for pattern_name, _, _ in occurrences if pattern_name == TRACEBACK)
        score = 0.0 if tracebacks else 1.0 - SCORE_PENALTY_PER_LINE * len(occurrences)
        details = {'message_lines': len(messages), 'distinct_suspicious_lines': len(occurrences),
                   'suspicious_lines_by_pattern': dict(Counter(pattern_name for pattern_name, _, _ in occurrences))}
        if not occurrences:
            return self.passed('none of the ' + counted(len(messages), 'log line') + ' reports a problem',
                               details=details)
        findings = [self.finding(line, severity=SEVERITY_CRITICAL if pattern_name == TRACEBACK else SEVERITY_WARNING,
                                 evidence={'pattern': pattern_name, 'stage': stage, 'times_printed': count})
                    for (pattern_name, line, stage), count in occurrences.most_common(FINDINGS_SHOWN)]
        summary = (counted(len(occurrences), 'distinct problem line') + ' among ' + counted(len(messages), 'log line')
                   + (' (' + counted(tracebacks, 'unhandled traceback') + ')' if tracebacks else ''))
        suggestions = ['Go through the listed lines: each one is a problem the agent caught and carried on from. Fix '
                       'the cause, or, when the fallback is the intended behaviour, reword the line so it reads as '
                       'information and not as a failure.']
        if tracebacks:
            suggestions.insert(0, 'A traceback in the log is an exception nobody handled: catch it where it is raised '
                                  'and turn it into a clear error of that step.')
        return self.scored(score, summary, findings=findings, suggestions=suggestions if score < self.pass_threshold
                           else [], details=details)

    @staticmethod
    def suspicious_pattern_of(line):
        """The name of the first SUSPICIOUS_PATTERNS entry the line matches, or None for a harmless line."""
        if line.startswith(IGNORED_LINE_PREFIXES):
            return None
        for harmless in HARMLESS_PHRASES:
            line = harmless.sub(' ', line)
        return next((name for name, pattern in SUSPICIOUS_PATTERNS if pattern.search(line)), None)
