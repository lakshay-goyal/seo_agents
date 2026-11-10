"""ToolCallFailureRateEvaluator: how many tool calls failed?

    failure rate = tool calls that finished with status error / tool calls logged
    passes while the rate is at most SEO_EVAL_MAX_TOOL_ERROR_RATE (default 0.10); score = 1 - rate

A few failed calls are normal for an agent that talks to the outside world (a page that times out, a provider that
has no data), which is why this is a rate with a budget and not "zero failures". The failures are still listed when
the evaluator passes, grouped by '<tool>.<method>' with the first error text, so a tool that always fails stands out.

The logger keeps the individual events of only the first calls of each method and then writes one
`tool_calls_suppressed` point with how many more ran. Those calls are not in the rate (their result is unknown); the
summary says how many there were, so nobody reads '2 of 40 failed' as the whole truth.
"""

from seo_agents.agent_evaluation.evaluation_domain_models import SEVERITY_INFO, SEVERITY_WARNING, EvaluationCategory
from seo_agents.agent_evaluation.evaluation_framework.base_evaluator import BaseEvaluator
from seo_agents.agent_evaluation.trajectory_evaluators.evaluator_helpers import (agent_point_events, agent_spans,
                                                                                 counted, ratio, short_text)
from seo_agents.shared.observability.agent_run_event import PointKind, SpanKind

NO_ERROR_TEXT = 'no error text was logged'


class ToolCallFailureRateEvaluator(BaseEvaluator):
    name = 'tool_call_failure_rate'
    category = EvaluationCategory.TOOL_USE
    description = 'The share of tool calls that failed is at most SEO_EVAL_MAX_TOOL_ERROR_RATE.'

    def not_applicable_reason(self, run):
        return None if agent_spans(run, SpanKind.TOOL_CALL) else 'the run log has no tool calls'

    def evaluate(self, run):
        calls = agent_spans(run, SpanKind.TOOL_CALL)
        failed = [call for call in calls if call.failed]
        failure_rate = ratio(len(failed), len(calls))
        allowed_rate = self.settings.max_tool_error_rate
        suppressed = self.suppressed_call_count(run)
        over_budget = failure_rate > allowed_rate
        failures_by_tool = self.failures_by_tool(failed)
        details = {'tool_calls': len(calls), 'failed_calls': len(failed), 'failure_rate': round(failure_rate, 4),
                   'allowed_rate': allowed_rate, 'calls_not_logged_individually': suppressed,
                   'failures_by_tool': {name: row['calls'] for name, row in failures_by_tool.items()}}
        summary = (str(len(failed)) + ' of ' + counted(len(calls), 'tool call') + ' failed ('
                   + self.percent(failure_rate) + ', allowed ' + self.percent(allowed_rate) + ')'
                   + ('; ' + str(suppressed) + ' more calls ran without individual log events and are not counted'
                      if suppressed else ''))
        findings = [self.finding(name + ' failed ' + counted(row['calls'], 'time') + ': ' + row['first_error'],
                                 severity=SEVERITY_WARNING if over_budget else SEVERITY_INFO,
                                 evidence={'tool_call': name, 'failed_calls': row['calls'], 'stages': row['stages'],
                                           'first_error': row['first_error']})
                    for name, row in failures_by_tool.items()]
        if not over_budget:
            return self.passed(summary, score=1.0 - failure_rate, findings=findings, details=details)
        worst = next(iter(failures_by_tool))
        return self.failed(summary, score=1.0 - failure_rate, findings=findings, details=details, suggestions=[
            worst + ' fails most often (' + failures_by_tool[worst]['first_error'] + '): handle that error inside '
            'the tool (retry, fallback, or a clear "no data" result) or fix the input the node gives it.'])

    @staticmethod
    def failures_by_tool(failed_calls):
        """{'<tool>.<method>': {'calls', 'first_error', 'stages'}}, the tool with the most failures first."""
        rows = {}
        for call in failed_calls:
            row = rows.setdefault(call.name, {'calls': 0, 'first_error': short_text(call.error or NO_ERROR_TEXT),
                                              'stages': []})
            row['calls'] += 1
            if call.stage not in row['stages']:
                row['stages'].append(call.stage)
        return dict(sorted(rows.items(), key=lambda item: item[1]['calls'], reverse=True))

    @staticmethod
    def suppressed_call_count(run):
        total = 0
        for event in agent_point_events(run, PointKind.TOOL_CALLS_SUPPRESSED):
            count = event.attributes.get('suppressed_calls')
            total += count if isinstance(count, int) else 0
        return total

    @staticmethod
    def percent(rate):
        return str(round(rate * 100, 1)) + '%'
