"""DeduplicateOpportunitiesNode ('deduplicate'): merge the same prospect found by several sources."""

from __future__ import annotations


class DeduplicateOpportunitiesNode:
    name = 'deduplicate'

    def __init__(self, workflow):
        self.workflow = workflow

    def __call__(self, state):
        opportunities, stats = self.workflow.deduplicator.deduplicate(state.get('opportunities') or [])
        return {'opportunities': opportunities, 'dedupe_stats': stats}
