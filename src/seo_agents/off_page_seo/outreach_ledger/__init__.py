"""Persistent outreach state and the only path to sending.

    outreach_status_transitions.py  the state machine (who may move which status to which)
    outreach_ledger.py              OutreachLedger: JSON ledger, idempotent upserts, human actions, suppression list
    outreach_execution_gate.py      OutreachExecutionGate: approval, opt-out, cooldown, follow-up limits, sender identity
    outreach_senders.py             OutboxFileOutreachSender (default, .eml files) / SmtpOutreachSender (opt-in)
"""
