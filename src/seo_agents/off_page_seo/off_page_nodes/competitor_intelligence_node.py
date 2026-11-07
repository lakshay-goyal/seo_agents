"""CompetitorIntelligenceNode ('competitors'): business, search and link-profile competitors with evidence."""

from __future__ import annotations

from seo_agents.shared.workflow_support.step_logger import log


class CompetitorIntelligenceNode:
    name = 'competitors'

    def __init__(self, workflow):
        self.workflow = workflow

    def __call__(self, state):
        competitors = self.workflow.competitor_collector.collect(state['profile'], state['context'])
        log('off-page: ' + str(len(competitors)) + ' competitors: ' + ', '.join(c.domain for c in competitors))
        return {'competitors': competitors}
