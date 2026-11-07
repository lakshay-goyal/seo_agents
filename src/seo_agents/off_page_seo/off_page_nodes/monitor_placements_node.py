"""MonitorPlacementsNode ('monitor'): live re-check of every reported / verified placement, then save the ledger."""

from __future__ import annotations

from seo_agents.off_page_seo.backlink_monitoring.backlink_verifier import BacklinkVerifier


class MonitorPlacementsNode:
    name = 'monitor'

    def __init__(self, workflow):
        self.workflow = workflow

    def __call__(self, state):
        ledger = state['ledger']
        verifier = BacklinkVerifier(self.workflow.page_client, now=self.workflow.now)
        events = self.workflow.placement_monitor.run(ledger, verifier, state['profile'].domain, self.workflow.settings)
        ledger.save()
        return {'monitoring_events': events, 'ledger_counts': ledger.counts_by_status()}
