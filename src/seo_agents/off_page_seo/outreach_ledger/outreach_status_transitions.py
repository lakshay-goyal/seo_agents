"""Which outreach status may follow which, and who may make the move ('system' = this pipeline, 'human' = a person
using the CLI). The table is the whole state machine; OutreachLedger.transition() refuses anything else.

    prospect_discovered --system--> outreach_prepared --human approve--> outreach_approved --send (human confirm)-->
    outreach_sent --human--> response_received --human--> placement_reported --system verify--> placement_verified
    placement_verified <--system--> placement_changed ; placement_verified/changed --system--> placement_lost

Key guarantees:
    - nothing becomes `placement_verified` except through the live check (system), after a placement was reported
      or a previously verified link is re-checked: a prospect is never counted as an acquired backlink
    - approval and sending are human moves; the system can never approve or send
    - `opted_out` is terminal for automated work: only a human can reopen it
"""

from __future__ import annotations

from seo_agents.off_page_seo.off_page_domain_models import OutreachStatus as S

SYSTEM, HUMAN = 'system', 'human'

ALLOWED_TRANSITIONS = {
    # (from, to): actors allowed to make the move
    (S.PROSPECT_DISCOVERED, S.OUTREACH_PREPARED): {SYSTEM},
    (S.PROSPECT_DISCOVERED, S.REJECTED): {SYSTEM, HUMAN},
    (S.PROSPECT_DISCOVERED, S.PLACEMENT_REPORTED): {HUMAN},        # a link appeared without outreach
    (S.OUTREACH_PREPARED, S.OUTREACH_APPROVED): {HUMAN},
    (S.OUTREACH_PREPARED, S.REJECTED): {SYSTEM, HUMAN},
    (S.OUTREACH_PREPARED, S.PROSPECT_DISCOVERED): {SYSTEM},          # no longer outreach-ready on a re-run
    (S.OUTREACH_PREPARED, S.PLACEMENT_REPORTED): {HUMAN},          # the publisher linked before any message
    (S.OUTREACH_APPROVED, S.PLACEMENT_REPORTED): {HUMAN},
    (S.OUTREACH_APPROVED, S.OUTREACH_SENT): {HUMAN},                 # through the execution gate, with confirmation
    (S.OUTREACH_APPROVED, S.OUTREACH_PREPARED): {HUMAN},             # approval withdrawn (draft to be edited)
    (S.OUTREACH_APPROVED, S.REJECTED): {HUMAN},
    (S.OUTREACH_SENT, S.OUTREACH_SENT): {HUMAN},                     # a follow-up (limited by the compliance policy)
    (S.OUTREACH_SENT, S.RESPONSE_RECEIVED): {HUMAN},
    (S.OUTREACH_SENT, S.CLOSED): {SYSTEM, HUMAN},                    # no response after the follow-up window
    (S.OUTREACH_SENT, S.PLACEMENT_REPORTED): {HUMAN},
    (S.RESPONSE_RECEIVED, S.PLACEMENT_REPORTED): {HUMAN},
    (S.RESPONSE_RECEIVED, S.CLOSED): {HUMAN},
    (S.PLACEMENT_REPORTED, S.PLACEMENT_VERIFIED): {SYSTEM},
    (S.PLACEMENT_REPORTED, S.PLACEMENT_REPORTED): {SYSTEM, HUMAN},   # checked, link not found (yet); or URL corrected
    (S.PLACEMENT_VERIFIED, S.PLACEMENT_CHANGED): {SYSTEM},
    (S.PLACEMENT_VERIFIED, S.PLACEMENT_LOST): {SYSTEM},
    (S.PLACEMENT_CHANGED, S.PLACEMENT_VERIFIED): {SYSTEM},
    (S.PLACEMENT_CHANGED, S.PLACEMENT_CHANGED): {SYSTEM},
    (S.PLACEMENT_CHANGED, S.PLACEMENT_LOST): {SYSTEM},
    (S.PLACEMENT_LOST, S.PLACEMENT_VERIFIED): {SYSTEM},              # the link came back
    (S.PLACEMENT_LOST, S.PLACEMENT_REPORTED): {HUMAN},
    (S.REJECTED, S.PROSPECT_DISCOVERED): {SYSTEM, HUMAN},            # system only when the system rejected it
    (S.CLOSED, S.PLACEMENT_REPORTED): {HUMAN},
    (S.OPTED_OUT, S.PROSPECT_DISCOVERED): {HUMAN},
}
# Any non-terminal status may move to opted_out when the publisher asks (human records it).
OPT_OUT_FROM = {S.PROSPECT_DISCOVERED, S.OUTREACH_PREPARED, S.OUTREACH_APPROVED, S.OUTREACH_SENT, S.RESPONSE_RECEIVED,
                S.CLOSED, S.REJECTED}

# Statuses in which the pipeline may still refresh an entry's evaluation and draft on a re-run.
SYSTEM_EDITABLE = {S.PROSPECT_DISCOVERED, S.OUTREACH_PREPARED, S.REJECTED}
# Statuses that mean "a live link is (or was) being tracked".
MONITORED = {S.PLACEMENT_REPORTED, S.PLACEMENT_VERIFIED, S.PLACEMENT_CHANGED, S.PLACEMENT_LOST}
# Statuses in which the publisher has been contacted (the domain cooldown applies).
CONTACTED = {S.OUTREACH_SENT, S.RESPONSE_RECEIVED, S.PLACEMENT_REPORTED, S.PLACEMENT_VERIFIED, S.PLACEMENT_CHANGED,
             S.PLACEMENT_LOST, S.CLOSED}


def allowed(current, target, actor):
    if target == S.OPTED_OUT:
        return actor == HUMAN and current in OPT_OUT_FROM
    return actor in ALLOWED_TRANSITIONS.get((current, target), set())
