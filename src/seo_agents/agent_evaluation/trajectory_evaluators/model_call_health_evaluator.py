"""ModelCallHealthEvaluator: did the model calls come back with a usable answer?

A model call is unhealthy when one of these is true (the first that applies is its reason):

    failed             the call finished with status error (the provider raised)
    never finished     the call started and the log has no end for it (a hang, or the process was killed)
    truncated          finish_reason is 'length': the answer was cut at the token limit, so JSON is usually broken
    empty output       the call succeeded and the logged answer is empty text (and it was not a tool-call turn).
                       An answer that was not logged at all (SEO_RUN_LOG_PROMPTS=0) is unknown, not empty.
    no output tokens   the call succeeded, reported input tokens and 0 output tokens. A call that reported no usage
                       at all (0 in, 0 out) is unknown, not empty.

    unhealthy rate = unhealthy calls / model calls;  passes while it is at most SEO_EVAL_MAX_MODEL_ERROR_RATE
    (default 0.10); score = 1 - rate

Unhealthy calls are listed per model label ('onpage:page-plan') and reason, also when the evaluator passes.
"""

from collections import Counter

from seo_agents.agent_evaluation.agent_run_record.agent_run_record import SPAN_UNFINISHED
from seo_agents.agent_evaluation.evaluation_domain_models import SEVERITY_INFO, SEVERITY_WARNING, EvaluationCategory
from seo_agents.agent_evaluation.evaluation_framework.base_evaluator import BaseEvaluator
from seo_agents.agent_evaluation.trajectory_evaluators.evaluator_helpers import agent_spans, counted, ratio, short_text
from seo_agents.shared.observability.agent_run_event import STATUS_ERROR, STATUS_OK, SpanKind

FAILED = 'failed'
NEVER_FINISHED = 'never finished'
TRUNCATED = 'truncated'
EMPTY_OUTPUT = 'empty output'
NO_OUTPUT_TOKENS = 'no output tokens'

FINISH_REASON_TOKEN_LIMIT = 'length'
FINISH_REASONS_WITHOUT_TEXT = ('tool_calls', 'function_call')   # the model asked for a tool: no text is expected

SUGGESTION_BY_REASON = {
    FAILED: 'Failed calls: read the `error` of the model_call span; a provider outage needs a retry or a fallback '
            'model, a bad request needs a fix in the prompt or the parameters.',
    NEVER_FINISHED: 'Calls that never finished: give the chat model a request timeout so a hanging provider becomes '
                    'an error the workflow can handle.',
    TRUNCATED: 'Truncated answers: raise max_tokens for that label, or ask for a shorter answer (fewer items per '
               'call); a cut-off JSON answer is rejected and paid for again.',
    EMPTY_OUTPUT: 'Empty answers: check the prompt of that label and whether the model is refusing; an empty answer '
                  'should be retried on a stronger tier.',
    NO_OUTPUT_TOKENS: 'Calls with 0 output tokens: the provider returned nothing; treat it like a failed call.',
}


class ModelCallHealthEvaluator(BaseEvaluator):
    name = 'model_call_health'
    category = EvaluationCategory.MODEL_USE
    description = ('The share of model calls that failed, never finished, were cut at the token limit or came back '
                   'empty is at most SEO_EVAL_MAX_MODEL_ERROR_RATE.')

    def not_applicable_reason(self, run):
        return None if agent_spans(run, SpanKind.MODEL_CALL) else 'the run log has no model calls'

    def evaluate(self, run):
        calls = agent_spans(run, SpanKind.MODEL_CALL)
        unhealthy = [(call, reason) for call in calls if (reason := self.unhealthy_reason(call))]
        unhealthy_rate = ratio(len(unhealthy), len(calls))
        allowed_rate = self.settings.max_model_error_rate
        over_budget = unhealthy_rate > allowed_rate
        by_label_and_reason = Counter((call.name, reason) for call, reason in unhealthy)
        first_error = {}
        for call, reason in unhealthy:
            first_error.setdefault((call.name, reason), short_text(call.error) if call.error else None)
        details = {'model_calls': len(calls), 'unhealthy_calls': len(unhealthy),
                   'unhealthy_rate': round(unhealthy_rate, 4), 'allowed_rate': allowed_rate,
                   'unhealthy_by_reason': dict(Counter(reason for _, reason in unhealthy))}
        findings = [self.finding(label + ': ' + counted(count, 'call') + ' ' + reason,
                                 severity=SEVERITY_WARNING if over_budget else SEVERITY_INFO,
                                 evidence={'label': label, 'reason': reason, 'calls': count,
                                           'first_error': first_error[(label, reason)]})
                    for (label, reason), count in by_label_and_reason.most_common()]
        summary = (str(len(unhealthy)) + ' of ' + counted(len(calls), 'model call') + ' unhealthy ('
                   + str(round(unhealthy_rate * 100, 1)) + '%, allowed ' + str(round(allowed_rate * 100, 1)) + '%)'
                   + (': ' + ', '.join(str(count) + ' ' + reason
                                       for reason, count in details['unhealthy_by_reason'].items())
                      if unhealthy else ''))
        if not over_budget:
            return self.passed(summary, score=1.0 - unhealthy_rate, findings=findings, details=details)
        return self.failed(summary, score=1.0 - unhealthy_rate, findings=findings, details=details,
                           suggestions=[SUGGESTION_BY_REASON[reason] for reason in details['unhealthy_by_reason']])

    @staticmethod
    def unhealthy_reason(call):
        """Why the call is unhealthy, or None for a healthy call."""
        if call.status == STATUS_ERROR:
            return FAILED
        if call.status == SPAN_UNFINISHED:
            return NEVER_FINISHED
        if call.status != STATUS_OK:
            return None   # skipped: nothing was asked of the model
        finish_reason = call.attribute('finish_reason')
        if finish_reason == FINISH_REASON_TOKEN_LIMIT:
            return TRUNCATED
        if finish_reason in FINISH_REASONS_WITHOUT_TEXT:
            return None
        if isinstance(call.output, str) and not call.output.strip():
            return EMPTY_OUTPUT
        if call.attribute('output_tokens') == 0 and (call.attribute('input_tokens') or 0) > 0:
            return NO_OUTPUT_TOKENS
        return None
