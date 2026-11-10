"""ProviderErrorIncidenceEvaluator: did the model provider itself fail (as opposed to the model's answer)?

The model client logs a `provider_error` point when a request to the provider fails, with `error_kind`:

    auth        the key is missing, wrong or out of credit. No retry can help and every later model call fails the
                same way, so a single one is critical and the score is 0.
    transport   a timeout, a dropped connection, a 5xx. The call is retried (`attempt` says which try failed), so a
                few are survivable. They fail the evaluator only when there are more of them than
                SEO_EVAL_MAX_MODEL_ERROR_RATE of the model calls (default 0.10); score = 1 - that share.

Any other error_kind is counted with the transport errors: unknown trouble is still trouble.
"""

from collections import Counter

from seo_agents.agent_evaluation.evaluation_domain_models import (SEVERITY_CRITICAL, SEVERITY_INFO, SEVERITY_WARNING,
                                                                  EvaluationCategory)
from seo_agents.agent_evaluation.evaluation_framework.base_evaluator import BaseEvaluator
from seo_agents.agent_evaluation.trajectory_evaluators.evaluator_helpers import (EMPTY_LOG_REASON, agent_point_events,
                                                                                 agent_spans, counted, ratio,
                                                                                 short_text)
from seo_agents.shared.observability.agent_run_event import PointKind, SpanKind

ERROR_KIND_AUTH = 'auth'


class ProviderErrorIncidenceEvaluator(BaseEvaluator):
    name = 'provider_error_incidence'
    category = EvaluationCategory.MODEL_USE
    description = ('The model provider rejected no request for authentication or credit, and its transport errors '
                   '(timeouts, 5xx) stayed within SEO_EVAL_MAX_MODEL_ERROR_RATE of the model calls.')

    def not_applicable_reason(self, run):
        return None if run.events else EMPTY_LOG_REASON

    def evaluate(self, run):
        errors = agent_point_events(run, PointKind.PROVIDER_ERROR)
        auth_errors = [event for event in errors if event.attributes.get('error_kind') == ERROR_KIND_AUTH]
        transport_errors = [event for event in errors if event.attributes.get('error_kind') != ERROR_KIND_AUTH]
        model_calls = len(agent_spans(run, SpanKind.MODEL_CALL))
        transport_rate = ratio(len(transport_errors), max(model_calls, len(transport_errors)))
        allowed_rate = self.settings.max_model_error_rate
        too_many_transport_errors = transport_rate > allowed_rate
        details = {'provider_errors': len(errors), 'auth_errors': len(auth_errors),
                   'transport_errors': len(transport_errors), 'model_calls': model_calls,
                   'transport_error_rate': round(transport_rate, 4), 'allowed_rate': allowed_rate,
                   'errors_by_provider': dict(Counter(event.name for event in errors))}
        if not errors:
            return self.passed('the model provider reported no errors', details=details)
        findings = self.findings_for(auth_errors, SEVERITY_CRITICAL) + self.findings_for(
            transport_errors, SEVERITY_WARNING if too_many_transport_errors else SEVERITY_INFO)
        summary = (counted(len(auth_errors), 'auth error') + ' and ' + counted(len(transport_errors), 'transport error')
                   + ' from the model provider for ' + counted(model_calls, 'model call'))
        if auth_errors:
            return self.failed(summary, score=0.0, findings=findings, details=details, suggestions=[
                'An auth error means the run could not use its models: check OPENROUTER_API_KEY (present, valid, with '
                'credit) before running again; nothing else in this report is meaningful until it is fixed.'])
        if too_many_transport_errors:
            return self.failed(summary, score=1.0 - transport_rate, findings=findings, details=details, suggestions=[
                'The provider was unreliable during this run: run again later, lower the concurrency of model calls, '
                'or configure a fallback model for the labels that failed.'])
        return self.passed(summary + ' (retried)', score=1.0 - transport_rate, findings=findings, details=details)

    def findings_for(self, errors, severity):
        """One finding per (provider label, error kind), with how many errors and the highest retry attempt."""
        groups = {}
        for event in errors:
            kind = str(event.attributes.get('error_kind') or 'unknown')
            group = groups.setdefault((event.name, kind), {'errors': 0, 'highest_attempt': 0,
                                                           'first_message': short_text(event.message or '')})
            group['errors'] += 1
            attempt = event.attributes.get('attempt')
            group['highest_attempt'] = max(group['highest_attempt'], attempt if isinstance(attempt, int) else 0)
        return [self.finding(label + ': ' + counted(group['errors'], kind + ' error') + ' (highest attempt '
                             + str(group['highest_attempt']) + ')', severity=severity,
                             evidence={'provider': label, 'error_kind': kind, **group})
                for (label, kind), group in groups.items()]
