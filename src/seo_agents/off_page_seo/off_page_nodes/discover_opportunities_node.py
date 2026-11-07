"""DiscoverOpportunitiesNode ('discover'): run every discovery strategy in order. A failing strategy is recorded
in `errors` and the others still run (partial results are better than none)."""

from __future__ import annotations

from seo_agents.shared.errors.error_reporting import describe_error
from seo_agents.shared.workflow_support.step_logger import log


class DiscoverOpportunitiesNode:
    name = 'discover'

    def __init__(self, workflow):
        self.workflow = workflow

    def __call__(self, state):
        found, errors = [], list(state.get('errors') or [])
        for strategy in self.workflow.strategies(state.get('strategies')):
            try:
                opportunities = strategy.discover(state['profile'], state['competitors'], state['context'])
            except Exception as error:  # noqa: BLE001 - one strategy must not stop the others
                errors.append(strategy.name + ': ' + describe_error(error, 200))
                continue
            log(f'off-page: {strategy.name} found {len(opportunities)}')
            found.extend(opportunities)
        return {'opportunities': found, 'errors': errors}
