"""UpdateLedgerNode ('ledger'): idempotent upsert of every opportunity into the ledger, then save it."""

from __future__ import annotations

from collections import Counter


class UpdateLedgerNode:
    name = 'ledger'

    def __init__(self, workflow):
        self.workflow = workflow

    def __call__(self, state):
        ledger = state['ledger']
        changes = Counter(ledger.upsert_opportunity(o) for o in state.get('opportunities') or [])
        ledger.save()
        return {'ledger_changes': dict(changes), 'ledger_counts': ledger.counts_by_status()}
