"""OutreachExecutionGate: the only path from an approved draft to a sent message. Every rule must pass.

    blocking_reasons(entry_id, kind)   [] when sending is allowed, else every reason it is not
    send(entry_id, sender, kind, confirm)   checks again, requires confirm=True, sends, records the send

Rules for the initial message (kind='initial'):
    G1 status is outreach_approved, and the approval was given for THIS draft (hash of the current subject, body,
       route and URL equals the hash stored at approval: any later edit, even by hand in ledger.json, blocks)
    G2 the channel is email (contact forms and submission pages are used by a person, by hand)
    G3 publisher domain and address are not suppressed (opt-out) and the domain is outside its contact cooldown
    G4 sender identity is configured: SEO_OFFPAGE_SENDER_NAME, SEO_OFFPAGE_SENDER_EMAIL and
       SEO_OFFPAGE_SENDER_POSTAL_ADDRESS (commercial email laws such as CAN-SPAM require a valid postal address),
       and the body no longer contains a [placeholder]
    G5 the body contains the opt-out sentence
    G6 no earlier send is still unconfirmed (write-ahead record: crash-safe, never a silent double send)
Rules for a follow-up (kind='follow_up'):
    F1 status is outreach_sent and no response was recorded
    F2 fewer than SEO_OFFPAGE_FOLLOW_UP_LIMIT follow-ups were sent (default 1)
    F3 at least SEO_OFFPAGE_FOLLOW_UP_DAYS (default 7) since the last message
    plus G2-G5.

Sending itself is a separate switch: the sender object decides where the message goes (an outbox folder by default;
SMTP only when SEO_OFFPAGE_SEND_ENABLED=1 and SMTP settings exist, see outreach_senders.py).
"""

from __future__ import annotations

import re

from seo_agents.off_page_seo.off_page_domain_models import OutreachStatus, draft_content_hash
from seo_agents.off_page_seo.outreach_ledger.outreach_ledger import days_between
from seo_agents.off_page_seo.outreach_preparation.outreach_packet_builder import OPT_OUT_SENTENCE
from seo_agents.utils.config import setting_text

PLACEHOLDER = re.compile(r'\[(?:Your [^\]]+)\]')
SENDER_ENV = ('SEO_OFFPAGE_SENDER_NAME', 'SEO_OFFPAGE_SENDER_EMAIL', 'SEO_OFFPAGE_SENDER_POSTAL_ADDRESS')
FOLLOW_UP_TEMPLATE = ('Hi,\n\nI wanted to follow up once on my note about {page}. No worries at all if it is not a fit; '
                      'this is the only follow-up I will send.\n\nBest,\n{sender}\n\n{opt_out}')


class OutreachBlocked(PermissionError):
    """Sending is not allowed; the message lists every failed rule."""


class OutreachExecutionGate:
    def __init__(self, ledger, settings, environment=None):
        self.ledger = ledger
        self.settings = settings
        self.environment = environment   # None = the process environment (sender identity settings, utils/config.py)

    def sender_identity(self):
        return {name: (setting_text(name, environment=self.environment) or '').strip() for name in SENDER_ENV}

    def message_for(self, entry, kind):
        draft = entry.get('draft') or {}
        if kind == 'initial':
            return draft.get('subject'), draft.get('body') or ''
        identity = self.sender_identity()
        page = (entry.get('snapshot') or {}).get('title') or (entry.get('snapshot') or {}).get('prospect_url')
        return ('Re: ' + (draft.get('subject') or ''))[:90], FOLLOW_UP_TEMPLATE.format(
            page=f'"{page}"' if page else 'your page', sender=identity['SEO_OFFPAGE_SENDER_NAME'], opt_out=OPT_OUT_SENTENCE)

    def blocking_reasons(self, entry_id, kind='initial'):
        entry = self.ledger.entry(entry_id)
        status = OutreachStatus(entry['status'])
        draft = entry.get('draft') or {}
        reasons = []
        if kind == 'initial':
            if status != OutreachStatus.OUTREACH_APPROVED:
                reasons.append(f'G1: status is {status.value}, not outreach_approved')
            approval = entry.get('approval') or {}
            if not approval or approval.get('draft_content_hash') != draft_content_hash(draft):
                reasons.append('G1: the draft changed after approval (or was never approved); approve it again')
        elif kind == 'follow_up':
            if status != OutreachStatus.OUTREACH_SENT:
                reasons.append(f'F1: status is {status.value}, not outreach_sent')
            if entry.get('responses'):
                reasons.append('F1: the publisher already responded')
            follow_ups = sum(1 for s in entry.get('sends') or [] if s.get('kind') == 'follow_up')
            if follow_ups >= self.settings.follow_up_limit:
                reasons.append(f'F2: follow-up limit reached ({follow_ups}/{self.settings.follow_up_limit})')
            last = max((s['at'] for s in entry.get('sends') or []), default=None)
            age = days_between(last, self.ledger.now()) if last else None
            if age is None or age < self.settings.follow_up_after_days:
                reasons.append(f'F3: wait {self.settings.follow_up_after_days} days after the last message')
        else:
            reasons.append('unknown send kind ' + str(kind))
        if entry.get('pending_send'):
            reasons.append('G6: a previous send started at ' + str(entry['pending_send'].get('at')) + ' and was not '
                           'recorded as finished; check your sent mail, then record it with `mark-sent --confirm`')
        if draft.get('channel') != 'email':
            reasons.append(f'G2: channel is {draft.get("channel")}; only email can be sent by the tool, use the route by hand')
        domain = (entry.get('snapshot') or {}).get('prospect_domain')
        if self.ledger.is_suppressed_domain(domain) or self.ledger.is_suppressed_address(draft.get('contact_route')):
            reasons.append('G3: the publisher opted out')
        if kind == 'initial':
            blocked = self.ledger.contact_block_reason(domain, self.settings, exclude_id=entry_id)
            if blocked:
                reasons.append('G3: ' + blocked)
        missing = [name for name, value in self.sender_identity().items() if not value]
        if missing:
            reasons.append('G4: sender identity not configured: ' + ', '.join(missing))
        subject, body = self.message_for(entry, kind)
        if PLACEHOLDER.search(body or '') or PLACEHOLDER.search(subject or ''):
            reasons.append('G4: the message still contains a [Your ...] placeholder; edit and re-approve the draft')
        if OPT_OUT_SENTENCE not in (body or ''):
            reasons.append('G5: the opt-out sentence is missing')
        return reasons

    def send(self, entry_id, sender, kind='initial', confirm=False):
        reasons = self.blocking_reasons(entry_id, kind)
        if not confirm:
            reasons.append('confirmation missing: pass --confirm to send')
        if reasons:
            raise OutreachBlocked(entry_id + ': ' + ' | '.join(reasons))
        entry = self.ledger.entry(entry_id)
        identity = self.sender_identity()
        subject, body = self.message_for(entry, kind)
        # write-ahead: persist the intent BEFORE sending, so a crash between send and save can never lead to a
        # silent second send (G6 blocks until a person confirms what happened)
        entry['pending_send'] = {'at': self.ledger.now(), 'kind': kind, 'route': entry['draft']['contact_route']}
        self.ledger.save()
        result = sender.send(to=entry['draft']['contact_route'], subject=subject, body=body,
                             from_name=identity['SEO_OFFPAGE_SENDER_NAME'], from_address=identity['SEO_OFFPAGE_SENDER_EMAIL'],
                             postal_address=identity['SEO_OFFPAGE_SENDER_POSTAL_ADDRESS'], reference=entry_id)
        self.ledger.record_send(entry_id, kind=kind, channel='email', route=entry['draft']['contact_route'],
                                delivered_by=result['delivered_by'], message_id=result.get('message_id'))
        self.ledger.save()
        return result
