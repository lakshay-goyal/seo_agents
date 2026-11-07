"""OutreachLedger: the persistent record of every prospect, draft, approval, send, response and live link check.

One JSON file (default seo_reports/offpage/ledger.json; SEO_OFFPAGE_LEDGER or --ledger override). Because the
pipeline clones the client repository on every run, a ledger committed to the repository (it is part of the reports
PR) is read again on the next run: that is what makes monitoring continuous without a new database or scheduler.

    upsert_opportunity(opportunity)   idempotent: same id -> same entry; only refreshes entries the system may edit
    transition(id, to, actor, note)   every status change goes through the table in outreach_status_transitions.py
    approve / reject / record_send / record_response / report_placement / opt_out     human actions (CLI)
    record_observation(id, observation)   live link checks (backlink_monitoring/)
    contact_block_reason(domain)      opted out, or contacted within the cooldown window
    existing_draft(id, packet_hash)   reuse a draft when its inputs did not change

File writes are atomic (temporary file + rename) and sorted, so repeated runs produce stable diffs.
"""

from __future__ import annotations

from datetime import datetime
import json
from pathlib import Path

from seo_agents.off_page_seo.off_page_domain_models import (ActionCategory, OutreachDraft, OutreachStatus,
                                                            draft_content_hash, plain)
from seo_agents.off_page_seo.outreach_ledger.outreach_status_transitions import (CONTACTED, HUMAN, MONITORED, SYSTEM,
                                                                                 SYSTEM_EDITABLE, allowed)
from seo_agents.shared.workflow_support.utc_timestamp import utc_now_iso_with_z_suffix

LEDGER_SCHEMA = 'seo-agents/offpage-ledger@1'
MAX_OBSERVATIONS = 20


class LedgerTransitionError(ValueError):
    """A status change the state machine does not allow (wrong order or wrong actor)."""


def parse_time(value):
    try:
        return datetime.fromisoformat(str(value))
    except (TypeError, ValueError):
        return None


def is_human_edited(draft):
    return bool(draft) and str(draft.get('writer') or '').startswith('edited by ')


def days_between(earlier, later):
    a, b = parse_time(earlier), parse_time(later)
    return (b - a).total_seconds() / 86400 if a and b else None


class OutreachLedger:
    def __init__(self, path, *, now=utc_now_iso_with_z_suffix):
        self.path = Path(path)
        self.now = now
        self.data = {'schema': LEDGER_SCHEMA, 'entries': {}, 'suppression': {'domains': [], 'addresses': []}}
        if self.path.exists():
            loaded = json.loads(self.path.read_text())
            if not isinstance(loaded, dict) or loaded.get('schema') != LEDGER_SCHEMA or not isinstance(loaded.get('entries'), dict):
                # never start empty over an existing file: that would erase approvals, sends and opt-outs on save()
                raise LedgerTransitionError(f'{self.path} is not a {LEDGER_SCHEMA} ledger (schema or entries missing); '
                                            'fix or move the file, nothing was changed')
            self.data = loaded
            self.data.setdefault('suppression', {'domains': [], 'addresses': []})

    # ---------------------------------------------------------------- storage
    @property
    def entries(self):
        return self.data['entries']

    def entry(self, opportunity_id):
        if opportunity_id not in self.entries:
            raise KeyError('no ledger entry ' + opportunity_id)
        return self.entries[opportunity_id]

    def save(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.data['updated_at'] = self.now()
        tmp = self.path.with_suffix('.tmp')
        tmp.write_text(json.dumps(self.data, indent=2, sort_keys=True, ensure_ascii=False) + '\n')
        tmp.replace(self.path)
        return str(self.path)

    # ---------------------------------------------------------------- state machine
    def transition(self, opportunity_id, target, actor, note=''):
        entry = self.entry(opportunity_id)
        current = OutreachStatus(entry['status'])
        target = OutreachStatus(target)
        if not allowed(current, target, actor):
            raise LedgerTransitionError(f'{opportunity_id}: {current.value} -> {target.value} is not allowed for {actor}')
        entry['status'] = target.value
        entry['history'].append({'at': self.now(), 'from': current.value, 'to': target.value, 'actor': actor, 'note': note})
        return entry

    # ---------------------------------------------------------------- pipeline (system) updates
    def upsert_opportunity(self, opportunity):
        """Create or refresh the entry of one evaluated opportunity. Returns 'created' | 'updated' | 'unchanged'."""
        now = self.now()
        snapshot = {'type': opportunity.type.value, 'prospect_domain': opportunity.prospect_domain,
                    'prospect_url': opportunity.prospect_url, 'title': opportunity.title,
                    'action': opportunity.action.value if opportunity.action else None,
                    'action_reasons': list(opportunity.action_reasons),
                    'score': opportunity.evaluation.score if opportunity.evaluation else None,
                    'risk': opportunity.evaluation.risk.level.value if opportunity.evaluation else None,
                    'priority': opportunity.priority,
                    'target_url': opportunity.match.page_url if opportunity.match else None}
        existing = self.entries.get(opportunity.id)
        if existing is None:
            self.entries[opportunity.id] = {'id': opportunity.id, 'status': OutreachStatus.PROSPECT_DISCOVERED.value,
                                            'first_seen': now, 'last_seen': now, 'history': [
                                                {'at': now, 'from': None, 'to': OutreachStatus.PROSPECT_DISCOVERED.value,
                                                 'actor': SYSTEM, 'note': 'discovered by ' + ', '.join(opportunity.sources)}],
                                            'snapshot': snapshot, 'draft': None, 'approval': None, 'sends': [],
                                            'responses': [], 'placement': None, 'observations': [],
                                            'consecutive_failed_checks': 0}
            self.sync_system_status(opportunity)
            return 'created'
        existing['last_seen'] = now
        if OutreachStatus(existing['status']) not in SYSTEM_EDITABLE:
            return 'unchanged'   # a human has acted on it: never overwrite approved / sent / tracked entries
        before = json.dumps([existing['snapshot'], existing['draft']], sort_keys=True, default=str)
        existing['snapshot'] = snapshot
        self.sync_system_status(opportunity)
        after = json.dumps([existing['snapshot'], existing['draft']], sort_keys=True, default=str)
        return 'updated' if before != after else 'unchanged'

    def sync_system_status(self, opportunity):
        entry = self.entries[opportunity.id]
        status = OutreachStatus(entry['status'])
        last_actor = entry['history'][-1]['actor'] if entry['history'] else SYSTEM
        if opportunity.action == ActionCategory.REJECTED:
            if status != OutreachStatus.REJECTED:
                self.transition(opportunity.id, OutreachStatus.REJECTED, SYSTEM, '; '.join(opportunity.action_reasons)[:300])
            return
        if status == OutreachStatus.REJECTED:
            if last_actor != SYSTEM:
                return   # a reviewer rejected it: the pipeline does not reopen it
            self.transition(opportunity.id, OutreachStatus.PROSPECT_DISCOVERED, SYSTEM, 'no longer rejected on re-evaluation')
            status = OutreachStatus.PROSPECT_DISCOVERED
        draft = opportunity.outreach
        is_message = draft is not None and draft.channel != 'manual_task'
        human_edited = is_human_edited(entry.get('draft'))
        if draft is not None and not human_edited:
            entry['draft'] = plain(draft)   # a person's edit is never replaced by a regenerated draft
        if is_message and status == OutreachStatus.PROSPECT_DISCOVERED:
            self.transition(opportunity.id, OutreachStatus.OUTREACH_PREPARED, SYSTEM, 'draft prepared by ' + draft.writer)
        elif (not is_message and status == OutreachStatus.OUTREACH_PREPARED
              and opportunity.action != ActionCategory.READY_FOR_OUTREACH):
            # really no longer outreach-ready (risk, data, fit changed). The draft is KEPT for the record; an
            # opportunity that is only waiting (sibling first, draft budget, cooldown) keeps its prepared status.
            self.transition(opportunity.id, OutreachStatus.PROSPECT_DISCOVERED, SYSTEM, 'no longer outreach-ready: '
                            + '; '.join(opportunity.action_reasons)[:200])

    def existing_draft(self, opportunity_id, packet_hash):
        """The stored draft when its inputs are unchanged, or when a person edited it (an edit always wins)."""
        entry = self.entries.get(opportunity_id)
        draft = (entry or {}).get('draft')
        if not draft or draft.get('channel') == 'manual_task':
            return None
        if draft.get('packet_hash') != packet_hash and not is_human_edited(draft):
            return None
        fields = {k: draft.get(k) for k in OutreachDraft.__dataclass_fields__}
        return OutreachDraft(**fields)

    # ---------------------------------------------------------------- human actions
    def approve(self, opportunity_id, approved_by, note=''):
        entry = self.entry(opportunity_id)
        if not approved_by:
            raise LedgerTransitionError('approval needs the reviewer name (--by)')
        if not entry.get('draft') or entry['draft'].get('channel') == 'manual_task':
            raise LedgerTransitionError(opportunity_id + ': there is no outreach draft to approve')
        self.transition(opportunity_id, OutreachStatus.OUTREACH_APPROVED, HUMAN, note or 'approved by ' + approved_by)
        entry['approval'] = {'by': approved_by, 'at': self.now(), 'draft_content_hash': draft_content_hash(entry['draft'])}
        return entry

    def edit_draft(self, opportunity_id, edited_by, *, subject=None, body=None):
        """A person rewrites the draft (e.g. replaces a [Your name] placeholder). An approved draft goes back to
        outreach_prepared: the edited text must be approved again."""
        entry = self.entry(opportunity_id)
        draft = entry.get('draft')
        if not draft or draft.get('channel') == 'manual_task':
            raise LedgerTransitionError(opportunity_id + ': there is no outreach draft to edit')
        status = OutreachStatus(entry['status'])
        if status == OutreachStatus.OUTREACH_APPROVED:
            self.transition(opportunity_id, OutreachStatus.OUTREACH_PREPARED, HUMAN, 'approval withdrawn: draft edited')
            entry['approval'] = None
        elif status != OutreachStatus.OUTREACH_PREPARED:
            raise LedgerTransitionError(f'{opportunity_id}: a draft can only be edited before it is sent (status {status.value})')
        if subject is not None:
            draft['subject'] = subject
        if body is not None:
            draft['body'] = body
        draft['writer'] = 'edited by ' + edited_by
        draft['content_hash'] = draft_content_hash(draft)
        entry['history'].append({'at': self.now(), 'from': entry['status'], 'to': entry['status'], 'actor': HUMAN,
                                 'note': 'draft edited by ' + edited_by})
        return entry

    def reject(self, opportunity_id, rejected_by, reason):
        self.transition(opportunity_id, OutreachStatus.REJECTED, HUMAN, f'{rejected_by}: {reason}')
        return self.entry(opportunity_id)

    def record_send(self, opportunity_id, *, kind, channel, route, delivered_by, message_id=None):
        entry = self.entry(opportunity_id)
        self.transition(opportunity_id, OutreachStatus.OUTREACH_SENT, HUMAN, f'{kind} via {delivered_by}')
        entry.pop('pending_send', None)
        entry['sends'].append({'at': self.now(), 'kind': kind, 'channel': channel, 'route': route,
                               'delivered_by': delivered_by, 'message_id': message_id,
                               'draft_content_hash': draft_content_hash(entry.get('draft'))})
        return entry

    def record_response(self, opportunity_id, kind, note=''):
        entry = self.entry(opportunity_id)
        entry['responses'].append({'at': self.now(), 'kind': kind, 'note': note})
        if kind == 'opt_out':
            return self.opt_out(opportunity_id, note or 'publisher asked not to be contacted')
        self.transition(opportunity_id, OutreachStatus.RESPONSE_RECEIVED, HUMAN, f'{kind}: {note}'.strip(': '))
        if kind == 'negative':
            self.transition(opportunity_id, OutreachStatus.CLOSED, HUMAN, 'declined')
        return entry

    def report_placement(self, opportunity_id, page_url, expected_target=None):
        entry = self.entry(opportunity_id)
        self.transition(opportunity_id, OutreachStatus.PLACEMENT_REPORTED, HUMAN, 'reported at ' + page_url)
        entry['placement'] = {'page_url': page_url, 'reported_at': self.now(),
                              'expected_target': expected_target or (entry.get('snapshot') or {}).get('target_url')}
        entry['consecutive_failed_checks'] = 0
        return entry

    def opt_out(self, opportunity_id, note=''):
        """Suppress the publisher's domain and addresses. Before a placement the entry becomes opted_out; for a
        tracked placement the link keeps being monitored (the publisher asked not to be CONTACTED, which says nothing
        about the link) and only the suppression is recorded."""
        entry = self.entry(opportunity_id)
        if OutreachStatus(entry['status']) in MONITORED:
            entry['history'].append({'at': self.now(), 'from': entry['status'], 'to': entry['status'], 'actor': HUMAN,
                                     'note': 'opted out of contact: ' + note})
        else:
            self.transition(opportunity_id, OutreachStatus.OPTED_OUT, HUMAN, note)
        suppression = self.data['suppression']
        domain = (entry.get('snapshot') or {}).get('prospect_domain')
        if domain and domain not in suppression['domains']:
            suppression['domains'].append(domain)
        for send in entry.get('sends') or []:
            if send.get('route') and send['route'] not in suppression['addresses']:
                suppression['addresses'].append(send['route'])
        route = ((entry.get('draft') or {}).get('contact_route'))
        if route and route not in suppression['addresses']:
            suppression['addresses'].append(route)
        return entry

    # ---------------------------------------------------------------- monitoring
    def record_observation(self, opportunity_id, observation):
        entry = self.entry(opportunity_id)
        entry['observations'] = (entry.get('observations') or []) + [plain(observation)]
        entry['observations'] = entry['observations'][-MAX_OBSERVATIONS:]
        return entry

    def monitored_entries(self):
        return [e for e in self.entries.values() if OutreachStatus(e['status']) in MONITORED and e.get('placement')]

    # ---------------------------------------------------------------- compliance lookups
    def is_suppressed_address(self, address):
        return bool(address) and address.lower() in {a.lower() for a in self.data['suppression']['addresses']}

    def is_suppressed_domain(self, domain):
        return bool(domain) and domain.lower() in {d.lower() for d in self.data['suppression']['domains']}

    def last_contact_at(self, domain, exclude_id=None):
        times = [send['at'] for e in self.entries.values() if e['id'] != exclude_id
                 and (e.get('snapshot') or {}).get('prospect_domain') == domain
                 and OutreachStatus(e['status']) in CONTACTED for send in e.get('sends') or []]
        return max(times) if times else None

    def contact_block_reason(self, domain, settings, exclude_id=None):
        if self.is_suppressed_domain(domain):
            return f'{domain} opted out'
        last = self.last_contact_at(domain, exclude_id)
        if last is not None:
            age = days_between(last, self.now())
            if age is None:   # fail closed: an unreadable timestamp must not unlock contact
                return f'{domain}: last contact time unreadable ({last!r}); fix the ledger before contacting again'
            if age < settings.domain_cooldown_days:
                return f'{domain} was contacted {int(age)} day(s) ago (cooldown {settings.domain_cooldown_days} days)'
        return None

    def counts_by_status(self):
        counts = {}
        for entry in self.entries.values():
            counts[entry['status']] = counts.get(entry['status'], 0) + 1
        return dict(sorted(counts.items()))
