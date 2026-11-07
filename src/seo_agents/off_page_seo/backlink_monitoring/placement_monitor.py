"""PlacementMonitor: re-checks every tracked placement and moves it through the state machine.

For each ledger entry in placement_reported / placement_verified / placement_changed / placement_lost:

    link found                            reported / lost -> verified ("independently verified")
                                          verified        -> changed when anchor, rel, target or the surrounding
                                                             text changed substantially; else stays verified
                                          changed         -> verified when stable since the last check
    page answers 404 / 410                verified / changed -> lost (the page is gone)
    page reachable, link missing          reported -> stays reported ("not found yet"); verified / changed -> lost
    unreachable (5xx, timeout)            counted; -> lost only after SEO_OFFPAGE lost_after_failed_checks (2) checks
                                          in a row, because one failed request proves nothing
    not checked (fetch off, robots.txt,   no change and not counted: an unchecked page says nothing about the link
    client domain unknown)

It also closes sent outreach that got no answer: after the follow-up limit, and twice the follow-up delay since the
last message, an entry is closed ("no response").

Every check is stored as an observation in the ledger (the last 20 per entry), so the history of a link is auditable.
"""

from __future__ import annotations

from seo_agents.off_page_seo.off_page_domain_models import OutreachStatus as S
from seo_agents.off_page_seo.outreach_ledger.outreach_ledger import days_between
from seo_agents.off_page_seo.outreach_ledger.outreach_status_transitions import SYSTEM

GONE_STATUSES = {404, 410}
CONTEXT_CHANGE_THRESHOLD = 0.5   # word overlap (Jaccard) below this = the surrounding text was rewritten


def word_overlap(a, b):
    left, right = set((a or '').lower().split()), set((b or '').lower().split())
    if not left or not right:
        return 1.0 if left == right else 0.0
    return len(left & right) / len(left | right)


def link_changes(previous, current):
    """Human-readable differences between two observations that both found the link."""
    if not previous or not previous.get('link_found'):
        return []
    changes = []
    if (previous.get('anchor_text') or '') != (current.anchor_text or ''):
        changes.append(f'anchor text "{previous.get("anchor_text")}" -> "{current.anchor_text}"')
    if previous.get('qualifies_as') != current.qualifies_as:
        changes.append(f'link qualification {previous.get("qualifies_as")} -> {current.qualifies_as}')
    if (previous.get('href') or '').rstrip('/') != (current.href or '').rstrip('/'):
        changes.append(f'link target {previous.get("href")} -> {current.href}')
    if previous.get('page_noindex') != current.page_noindex and current.page_noindex:
        changes.append('the page became noindex')
    if word_overlap(previous.get('context_text'), current.context_text) < CONTEXT_CHANGE_THRESHOLD:
        changes.append('the text around the link was substantially rewritten')
    return changes


class PlacementMonitor:
    """Tool: run(ledger, verifier, client_domain, settings) -> [event dicts]."""

    def run(self, ledger, verifier, client_domain, settings):
        events = []
        for entry in ledger.monitored_entries():
            entry_id, status = entry['id'], S(entry['status'])
            previous = next((o for o in reversed(entry.get('observations') or []) if o.get('link_found')), None)
            placement = entry['placement']
            observation = verifier.verify(placement['page_url'], client_domain, placement.get('expected_target'))
            ledger.record_observation(entry_id, observation)
            target, note = self.decide(entry, status, observation, previous, settings)
            if target is not None:
                ledger.transition(entry_id, target, SYSTEM, note)
            events.append({'id': entry_id, 'page_url': placement['page_url'], 'from': status.value,
                           'to': (target or status).value, 'note': note, 'qualifies_as': observation.qualifies_as,
                           'http_status': observation.http_status})
        events.extend(self.close_unanswered(ledger, settings))
        return events

    def decide(self, entry, status, observation, previous, settings):
        if observation.check_skipped:
            return None, f'not checked ({observation.error}); status unchanged'
        if not observation.reachable:
            gone = observation.http_status in GONE_STATUSES
            entry['consecutive_failed_checks'] = entry.get('consecutive_failed_checks', 0) + 1
            failed = entry['consecutive_failed_checks']
            if status in (S.PLACEMENT_VERIFIED, S.PLACEMENT_CHANGED) and (gone or failed >= settings.lost_after_failed_checks):
                return S.PLACEMENT_LOST, f'page unreachable ({observation.error}); {failed} failed check(s) in a row'
            return None, f'page unreachable ({observation.error}); check {failed} of {settings.lost_after_failed_checks}'
        entry['consecutive_failed_checks'] = 0
        if not observation.link_found:
            if status == S.PLACEMENT_REPORTED:
                return S.PLACEMENT_REPORTED, 'page reachable but no link to the client site found (yet)'
            if status in (S.PLACEMENT_VERIFIED, S.PLACEMENT_CHANGED):
                return S.PLACEMENT_LOST, 'the link is no longer on the page'
            return None, 'still no link on the page'
        if status in (S.PLACEMENT_REPORTED, S.PLACEMENT_LOST):
            note = f'link found ({observation.qualifies_as}, anchor "{observation.anchor_text}")'
            if observation.target_matches is False:
                note += f'; it points to {observation.href}, not the expected page'
            return S.PLACEMENT_VERIFIED, note
        changes = link_changes(previous, observation)
        if changes:
            return S.PLACEMENT_CHANGED, '; '.join(changes)
        if status == S.PLACEMENT_CHANGED:
            return S.PLACEMENT_VERIFIED, 'stable since the last change'
        return None, 'link unchanged'

    def close_unanswered(self, ledger, settings):
        events = []
        for entry in list(ledger.entries.values()):
            if entry['status'] != S.OUTREACH_SENT.value or entry.get('responses'):
                continue
            follow_ups = sum(1 for s in entry.get('sends') or [] if s.get('kind') == 'follow_up')
            last = max((s['at'] for s in entry.get('sends') or []), default=None)
            age = days_between(last, ledger.now()) if last else None
            if follow_ups >= settings.follow_up_limit and age is not None and age >= 2 * settings.follow_up_after_days:
                ledger.transition(entry['id'], S.CLOSED, SYSTEM, 'no response after the follow-up window')
                events.append({'id': entry['id'], 'from': S.OUTREACH_SENT.value, 'to': S.CLOSED.value,
                               'note': 'no response'})
        return events
