"""MeasurePerformanceNode ('measure'): funnel, backlinks, GA4 referrals and Search Console windows."""

from __future__ import annotations


class MeasurePerformanceNode:
    name = 'measure'

    def __init__(self, workflow):
        self.workflow = workflow

    def __call__(self, state):
        measurement = self.workflow.performance_reporter.report(state['ledger'], state.get('opportunities') or [],
                                                                gsc=self.workflow.search_console, ga4=self.workflow.analytics)
        return {'measurement': measurement}
