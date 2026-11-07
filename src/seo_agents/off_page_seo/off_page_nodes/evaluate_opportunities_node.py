"""EvaluateOpportunitiesNode ('evaluate'): inspect each prospect page once, then score credibility and assess risk."""

from __future__ import annotations

from seo_agents.shared.errors.error_reporting import describe_error


class EvaluateOpportunitiesNode:
    name = 'evaluate'

    def __init__(self, workflow):
        self.workflow = workflow

    def __call__(self, state):
        profile, context = state['profile'], state['context']
        errors = list(state.get('errors') or [])
        for opportunity in state.get('opportunities') or []:
            try:
                self.workflow.inspector.inspect(opportunity, context, profile.domain)
                opportunity.evaluation = self.workflow.evaluator.evaluate(opportunity, profile)
            except Exception as error:  # noqa: BLE001 - one bad prospect must not stop the stage
                opportunity.evaluation = None   # unevaluated -> requires additional verification, never ready
                errors.append('evaluate ' + opportunity.id + ': ' + describe_error(error, 160))
        return {'opportunities': state.get('opportunities') or [], 'errors': errors}
