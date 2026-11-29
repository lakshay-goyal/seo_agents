"""RepeatedToolCallLoopEvaluator: is the agent asking the same question again and again?

An agent stuck in a loop (or simply doing redundant work) shows up in the log as the same tool method called with
the same input, inside the same parent span, many times. This evaluator groups the tool calls by

    (parent span, '<tool>.<method>', input)

and reports every group larger than SEO_EVAL_MAX_REPEATED_TOOL_CALLS (default 5).

A call whose input was not logged cannot be compared and is left out (the number is in the details). The input in
the log is a summary (long values are cut), so two very long inputs that differ only near the end can look identical;
a finding here is a strong hint, to be confirmed by reading the calls.

Score: 1 - calls beyond the limit / all tool calls.
"""

from collections import Counter

from seo_agents.agent_evaluation.evaluation_domain_models import EvaluationCategory
from seo_agents.agent_evaluation.evaluation_framework.base_evaluator import BaseEvaluator
from seo_agents.agent_evaluation.trajectory_evaluators.evaluator_helpers import agent_spans, counted, short_text
from seo_agents.shared.observability.agent_run_event import SpanKind

OUTSIDE_ANY_SPAN = 'outside any span'


class RepeatedToolCallLoopEvaluator(BaseEvaluator):
    name = 'repeated_tool_call_loop'
    category = EvaluationCategory.TOOL_USE
    description = ('No tool method was called with identical input more than SEO_EVAL_MAX_REPEATED_TOOL_CALLS times '
                   'inside one parent span.')

    def not_applicable_reason(self, run):
        return None if agent_spans(run, SpanKind.TOOL_CALL) else 'the run log has no tool calls'

    def evaluate(self, run):
        calls = agent_spans(run, SpanKind.TOOL_CALL)
        comparable = [call for call in calls if call.input is not None]
        limit = self.settings.max_repeated_tool_calls
        identical_calls = Counter((call.parent_span_id, call.name, short_text(call.input, 2000)) for call in comparable)
        loops = [(key, count) for key, count in identical_calls.most_common() if count > limit]
        calls_beyond_limit = sum(count - limit for _, count in loops)
        details = {'tool_calls': len(calls), 'calls_without_logged_input': len(calls) - len(comparable),
                   'allowed_identical_calls': limit, 'loops': len(loops), 'calls_beyond_limit': calls_beyond_limit}
        if not loops:
            return self.passed('no tool call was repeated with identical input more than ' + counted(limit, 'time')
                               + ' (' + counted(len(comparable), 'call') + ' compared)', details=details)
        findings = [self.finding(tool_call + ' was called ' + str(count) + ' times with identical input inside '
                                 + self.parent_name(run, parent_span_id),
                                 evidence={'tool_call': tool_call, 'calls': count,
                                           'parent': self.parent_name(run, parent_span_id),
                                           'input': short_text(call_input, 300)})
                    for (parent_span_id, tool_call, call_input), count in loops]
        (worst_parent, worst_tool_call, _), worst_count = loops[0]
        return self.failed(
            counted(len(loops), 'identical tool call') + ' repeated more than ' + counted(limit, 'time') + '; worst: '
            + worst_tool_call + ' x' + str(worst_count), score=1.0 - calls_beyond_limit / len(calls),
            findings=findings, details=details,
            suggestions=['Inside ' + self.parent_name(run, worst_parent) + ', call ' + worst_tool_call + ' once and '
                         'reuse the result (or cache it by input); when the repeats come from a retry or a model '
                         'loop, add a stop condition that notices an unchanged answer.'])

    @staticmethod
    def parent_name(run, parent_span_id):
        parent = run.spans_by_id.get(parent_span_id)
        return OUTSIDE_ANY_SPAN if parent is None else parent.kind + ' ' + parent.name
