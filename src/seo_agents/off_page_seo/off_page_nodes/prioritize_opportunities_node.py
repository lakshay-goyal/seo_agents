"""PrioritizeOpportunitiesNode ('prioritize'): match each opportunity to a client page, choose its action category
and priority (risk first, then data sufficiency, page fit and score)."""

from __future__ import annotations

from seo_agents.off_page_seo.off_page_domain_models import ActionCategory
from seo_agents.shared.errors.error_reporting import describe_error


class PrioritizeOpportunitiesNode:
    name = 'prioritize'

    def __init__(self, workflow):
        self.workflow = workflow

    def __call__(self, state):
        opportunities = state.get('opportunities') or []
        errors = list(state.get('errors') or [])
        for opportunity in opportunities:
            try:
                opportunity.match = self.workflow.matcher.match(opportunity, state['profile'])
                self.workflow.prioritizer.prioritize(opportunity, self.workflow.settings)
            except Exception as error:  # noqa: BLE001 - one bad prospect must not stop the stage
                opportunity.action = ActionCategory.MANUAL_REVIEW
                opportunity.action_reasons = ['could not be prioritised: ' + describe_error(error, 120)]
                errors.append('prioritize ' + opportunity.id + ': ' + describe_error(error, 160))
        opportunities.sort(key=lambda o: (-o.priority, o.id))
        return {'opportunities': opportunities, 'errors': errors}
