"""OffPagePerformanceReporter: off-page activity and outcomes, with observed facts, estimates and inferences apart.

Sections of measurement.json (each says where its numbers come from):
    funnel                 internal ledger records: discovered -> qualified -> prepared -> approved -> sent -> replied
                           -> placements verified (only live-verified links count as acquired)
    backlinks              unique verified referring domains, new / lost verified links in the window, link
                           qualification (followed / nofollow / sponsored / ugc) from the latest live checks
    by_opportunity_type    which strategies turned outreach into verified placements (small numbers: indicative only)
    effort                 ESTIMATED hours (per-type planning estimates, not time tracking)
    referral_traffic       GA4 (first-party): sessions, engaged sessions and key events from verified linking domains
    organic_search         Search Console (first-party): clicks / impressions of each target page, 28 days before the
                           first verified link vs 28 days after. Reported as a CORRELATION: rankings move for many
                           reasons (content changes, algorithm updates, seasonality, competitors), so no link is
                           credited with a change
    limitations            what could not be measured and why

When a source is not configured the section says `available: false` with the reason; no number is ever filled in.
"""

from __future__ import annotations

from collections import Counter, defaultdict
from datetime import timedelta

from seo_agents.off_page_seo.off_page_domain_models import OutreachStatus as S
from seo_agents.off_page_seo.outreach_ledger.outreach_ledger import parse_time
from seo_agents.off_page_seo.opportunity_evaluation.opportunity_prioritizer import EFFORT_HOURS_ESTIMATE
from seo_agents.shared.errors.error_reporting import describe_error

WINDOW_DAYS = 28
GSC_LAG_DAYS = 3
VERIFIED = {S.PLACEMENT_VERIFIED.value, S.PLACEMENT_CHANGED.value}
QUALIFIED_ACTIONS = {'ready_for_outreach', 'requires_content_improvement', 'requires_new_content_research'}
STANDARD_LIMITATIONS = [
    'Search Console has no API for its Links report, so links nobody reported are not tracked here.',
    'Third-party metrics (domain rank, spam score) are estimates from that provider\'s own crawler, not Google data.',
    'A verified link shows that the reference exists now; it does not show how Google values it.',
    'Before/after search numbers are correlations, not proof that a link caused a change.',
]


def date_only(value):
    moment = parse_time(value)
    return moment.date() if moment else None


class OffPagePerformanceReporter:
    """Tool: report(ledger, opportunities, gsc=None, ga4=None) -> measurement dict."""

    def report(self, ledger, opportunities=(), gsc=None, ga4=None):
        now = parse_time(ledger.now())
        entries = list(ledger.entries.values())
        report = {'generated_at': ledger.now(), 'window_days': WINDOW_DAYS,
                  'funnel': self.funnel(entries), 'backlinks': self.backlinks(entries, now),
                  'by_opportunity_type': self.by_type(entries), 'effort': self.effort(opportunities),
                  'limitations': list(STANDARD_LIMITATIONS)}
        verified = [e for e in entries if e['status'] in VERIFIED]
        report['referral_traffic'] = self.referral_traffic(verified, ga4, now)
        report['organic_search'] = self.organic_search(verified, gsc, now)
        for name in ('referral_traffic', 'organic_search'):
            if not report[name].get('available'):
                report['limitations'].append(name + ': ' + report[name].get('reason', 'unavailable'))
        return report

    # ---------------------------------------------------------------- internal records
    @staticmethod
    def funnel(entries):
        statuses = Counter(e['status'] for e in entries)
        responses = [r for e in entries for r in e.get('responses') or []]
        return {'source': 'ledger (internal records)',
                'discovered': len(entries),
                'qualified': sum(1 for e in entries if (e.get('snapshot') or {}).get('action') in QUALIFIED_ACTIONS),
                'rejected_or_high_risk': sum(1 for e in entries if (e.get('snapshot') or {}).get('action') == 'rejected'
                                             or (e.get('snapshot') or {}).get('risk') in ('high', 'critical')),
                'outreach_prepared': sum(1 for e in entries if (e.get('draft') or {}).get('channel') not in (None, 'manual_task')),
                'outreach_approved': sum(1 for e in entries if e.get('approval')),
                'outreach_sent': sum(1 for e in entries if e.get('sends')),
                'follow_ups_sent': sum(1 for e in entries for s in e.get('sends') or [] if s.get('kind') == 'follow_up'),
                'replies': len(responses), 'positive_replies': sum(1 for r in responses if r.get('kind') == 'positive'),
                'opted_out': statuses.get(S.OPTED_OUT.value, 0),
                'placements_reported': sum(1 for e in entries if e.get('placement')),
                'placements_verified': sum(1 for e in entries if e['status'] in VERIFIED),
                'placements_lost': statuses.get(S.PLACEMENT_LOST.value, 0),
                'by_status': dict(sorted(statuses.items()))}

    @staticmethod
    def backlinks(entries, now):
        since = now - timedelta(days=WINDOW_DAYS) if now else None
        new, lost = [], []
        for entry in entries:
            for step in entry.get('history') or []:
                moment = parse_time(step.get('at'))
                if since is None or moment is None or moment < since:
                    continue
                if step.get('to') == S.PLACEMENT_VERIFIED.value and step.get('from') in (S.PLACEMENT_REPORTED.value, S.PLACEMENT_LOST.value):
                    new.append(entry['id'])
                if step.get('to') == S.PLACEMENT_LOST.value:
                    lost.append(entry['id'])
        attributes = Counter()
        domains = set()
        for entry in entries:
            if entry['status'] not in VERIFIED:
                continue
            latest = next((o for o in reversed(entry.get('observations') or []) if o.get('link_found')), None)
            attributes[(latest or {}).get('qualifies_as') or 'unknown'] += 1
            domains.add((entry.get('snapshot') or {}).get('prospect_domain'))
        return {'source': 'live link checks (observed)', 'unique_verified_referring_domains': len(domains - {None}),
                'new_verified_in_window': sorted(set(new)), 'lost_in_window': sorted(set(lost)),
                'link_qualification': dict(attributes)}

    @staticmethod
    def by_type(entries):
        rows = defaultdict(Counter)
        for entry in entries:
            kind = (entry.get('snapshot') or {}).get('type') or 'unknown'
            rows[kind]['discovered'] += 1
            rows[kind]['sent'] += 1 if entry.get('sends') else 0
            rows[kind]['positive_replies'] += sum(1 for r in entry.get('responses') or [] if r.get('kind') == 'positive')
            rows[kind]['verified'] += 1 if entry['status'] in VERIFIED else 0
        out = {}
        for kind, counts in sorted(rows.items()):
            out[kind] = {**counts, 'verified_per_sent': round(counts['verified'] / counts['sent'], 2) if counts['sent'] else None}
        return out

    @staticmethod
    def effort(opportunities):
        hours = Counter()
        for opportunity in opportunities:
            if opportunity.action and opportunity.action.value == 'ready_for_outreach':
                hours[opportunity.type.value] += EFFORT_HOURS_ESTIMATE.get(opportunity.type, 0)
        return {'kind': 'estimate', 'note': 'planning estimate per opportunity type, not tracked time',
                'ready_for_outreach_hours': dict(hours), 'total_hours': round(sum(hours.values()), 1)}

    # ---------------------------------------------------------------- first-party analytics
    @staticmethod
    def referral_traffic(verified, ga4, now):
        if ga4 is None or not getattr(ga4, 'available', False):
            return {'available': False, 'reason': 'GA4 not configured (GA4_PROPERTY_ID + OAuth); referral sessions unknown'}
        if not verified:
            return {'available': True, 'source': 'ga4 (first-party)', 'domains': {}, 'note': 'no verified placements yet'}
        end = (now.date() - timedelta(days=1)).isoformat()
        start = (now.date() - timedelta(days=WINDOW_DAYS)).isoformat()
        try:
            rows = ga4.referral_sessions(start, end)
        except Exception as error:  # noqa: BLE001 - optional source
            return {'available': False, 'reason': 'GA4 request failed: ' + describe_error(error, 160)}
        domains = {(e.get('snapshot') or {}).get('prospect_domain') for e in verified} - {None}
        totals = {d: {'sessions': 0, 'engaged_sessions': 0, 'key_events': 0, 'seen': False} for d in domains}
        for row in rows:
            source = (row.get('source') or '').removeprefix('www.')
            for domain in domains:
                if source == domain or source.endswith('.' + domain):
                    bucket = totals[domain]
                    bucket['seen'] = True
                    for key in ('sessions', 'engaged_sessions', 'key_events'):
                        bucket[key] += row.get(key) or 0
        return {'available': True, 'source': 'ga4 (first-party)', 'window': [start, end],
                'domains': {d: (v if v.pop('seen') else {'note': 'no referral rows for this source in the window (unknown, not zero)'})
                            for d, v in totals.items()}}

    @staticmethod
    def organic_search(verified, gsc, now):
        if gsc is None or not getattr(gsc, 'available', False):
            return {'available': False, 'reason': 'Search Console not configured (GSC_*); page clicks / impressions unknown'}
        pages = []
        for entry in verified:
            latest = next((o for o in reversed(entry.get('observations') or []) if o.get('link_found')), {})
            target = (latest.get('href') or (entry.get('placement') or {}).get('expected_target')
                      or (entry.get('snapshot') or {}).get('target_url'))   # the page the live link really points to
            first = next((date_only(h['at']) for h in entry.get('history') or [] if h.get('to') == S.PLACEMENT_VERIFIED.value), None)
            if not target or not first:
                continue
            row = {'target_url': target, 'first_verified': first.isoformat(), 'kind': 'correlation_only'}
            before = (first - timedelta(days=WINDOW_DAYS), first - timedelta(days=1))
            after = (first, first + timedelta(days=WINDOW_DAYS - 1))
            latest_data = now.date() - timedelta(days=GSC_LAG_DAYS)
            try:
                row['before'] = gsc.page_totals(target, before[0].isoformat(), before[1].isoformat()) or {'note': 'no data (unknown)'}
                if after[1] <= latest_data:
                    row['after'] = gsc.page_totals(target, after[0].isoformat(), after[1].isoformat()) or {'note': 'no data (unknown)'}
                else:
                    row['after'] = {'note': f'pending: the {WINDOW_DAYS}-day window after verification ends {after[1].isoformat()}'}
            except Exception as error:  # noqa: BLE001 - optional source
                row['error'] = describe_error(error, 160)
            pages.append(row)
        return {'available': True, 'source': 'search_console (first-party)', 'pages': pages,
                'interpretation': 'correlation only; many factors move search performance'}
