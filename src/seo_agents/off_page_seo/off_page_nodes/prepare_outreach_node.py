"""PrepareOutreachNode ('outreach'): contact routes and approval-gated drafts for the best ready opportunities."""

from __future__ import annotations


class PrepareOutreachNode:
    name = 'outreach'

    def __init__(self, workflow):
        self.workflow = workflow

    def __call__(self, state):
        preparer = self.workflow.create_outreach_preparer()
        drafted = preparer.prepare(state.get('opportunities') or [], state['profile'], state['context'], state['ledger'],
                                   self.workflow.settings)
        return {'drafts_written': drafted, 'draft_failures': list(preparer.failures)}
