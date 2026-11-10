"""OffPageReportWriter: writes seo_reports/offpage/ (proposals and records only; nothing is sent or submitted).

    summary.json / summary.md    what ran, which data sources were available, counts per type and action, the top
                                 opportunities, the ledger funnel and the limitations (read this first)
    opportunities.json           every opportunity: evidence with provenance, factor scores, risk findings, missing
                                 data, matched client page, action category and reasons, contact route, draft
                                 (never the fetched text of the publisher's page: see opportunity_for_report)
    opportunities.csv            the same, one row each, for spreadsheets
    outreach/<id>.json           each prepared draft (requires_approval: true) with the claims and their evidence ids
    competitors.json             competitors by kind (search / business / link profile) with evidence
    discovery.json               search queries run, unavailable sources, errors, pages already linking to the client
    monitoring.json              this run's live link checks and state changes
    measurement.json             funnel, backlinks, referral and search measurements (see the performance reporter)
    ledger.json                  the persistent ledger (written by OutreachLedger.save, unless --ledger points elsewhere)
"""

from __future__ import annotations

import csv
from collections import Counter
import io
import json
from pathlib import Path

from seo_agents.off_page_seo.off_page_domain_models import plain
from seo_agents.shared.workflow_support.report_safe_paths import path_for_report

OFFPAGE_REPORT_SCHEMA = 'seo-agents/offpage@1'
TOP_OPPORTUNITIES = 15
CSV_COLUMNS = ('id', 'type', 'action', 'priority', 'score', 'confidence', 'risk', 'prospect_domain', 'prospect_url',
               'target_page', 'match_similarity', 'contact_channel', 'draft_writer', 'sources', 'reasons', 'missing_data')


def write_json(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False, default=str) + '\n')
    return str(path)


def opportunity_for_report(opportunity):
    """The opportunity as JSON, without `page_text`. That field holds up to 4000 characters of the publisher's own
    page; the run needs it in memory (page matching, credibility scoring), but the report is committed to the client's
    repository and must not carry other people's content. What the run observed on the page stays in `evidence` and
    `page_signals`."""
    row = plain(opportunity)
    row.pop('page_text', None)
    return row


def ledger_path_for_report(state):
    """Where the ledger is, relative to the repository (the folder that holds seo_reports/). A ledger kept elsewhere
    (SEO_OFFPAGE_LEDGER, --ledger) is named by its file name only. Without a reports folder in the state the path
    is left as given."""
    ledger_path, reports_dir = state.get('ledger_path'), state.get('reports_dir')
    if not ledger_path or not reports_dir:
        return ledger_path
    return path_for_report(ledger_path, Path(reports_dir).parent)


def short_row(o):
    e = o.evaluation
    return {'id': o.id, 'type': o.type.value, 'action': o.action.value if o.action else None, 'priority': o.priority,
            'score': e.score if e else None, 'confidence': e.confidence if e else None,
            'risk': e.risk.level.value if e else None, 'prospect': o.prospect_url or o.prospect_domain,
            'target_page': o.match.page_url if o.match else None, 'why': o.rationale,
            'next_step': '; '.join(o.action_reasons)}


class OffPageReportWriter:
    """Tool: write(out_dir, state) -> {'out_dir', 'files', 'summary'}."""

    def write(self, out_dir, state):
        out = Path(out_dir)
        out.mkdir(parents=True, exist_ok=True)
        opportunities = state.get('opportunities') or []
        files = []
        for stale in (out / 'outreach').glob('*.json') if (out / 'outreach').is_dir() else []:
            stale.unlink()   # drafts are re-written every run from the current opportunities
        for opportunity in opportunities:
            draft = opportunity.outreach
            if draft is not None and draft.channel != 'manual_task':
                files.append(write_json(out / 'outreach' / (opportunity.id + '.json'), {
                    'schema': OFFPAGE_REPORT_SCHEMA, 'status': 'prepared, requires human approval', **plain(draft),
                    'prospect': opportunity.prospect_url or opportunity.prospect_domain, 'contact': opportunity.contact,
                    'approve_with': f'python -m seo_agents.off_page_seo approve {opportunity.id} --by "<your name>"'}))
        files.append(write_json(out / 'opportunities.json', {'schema': OFFPAGE_REPORT_SCHEMA,
                                                             'opportunities': [opportunity_for_report(o)
                                                                               for o in opportunities]}))
        files.append(self.write_csv(out / 'opportunities.csv', opportunities))
        files.append(write_json(out / 'competitors.json', {'schema': OFFPAGE_REPORT_SCHEMA,
                                                           'competitors': plain(state.get('competitors') or [])}))
        context = state.get('discovery') or {}
        files.append(write_json(out / 'discovery.json', {'schema': OFFPAGE_REPORT_SCHEMA, **context}))
        files.append(write_json(out / 'monitoring.json', {'schema': OFFPAGE_REPORT_SCHEMA,
                                                          'events': state.get('monitoring_events') or []}))
        files.append(write_json(out / 'measurement.json', {'schema': OFFPAGE_REPORT_SCHEMA, **(state.get('measurement') or {})}))
        summary = self.summary(state)
        files.append(write_json(out / 'summary.json', summary))
        path = out / 'summary.md'
        path.write_text(self.summary_markdown(summary))
        files.append(str(path))
        return {'out_dir': str(out), 'files': files, 'summary': summary}

    @staticmethod
    def write_csv(path, opportunities):
        buffer = io.StringIO()
        writer = csv.DictWriter(buffer, fieldnames=CSV_COLUMNS)
        writer.writeheader()
        for o in sorted(opportunities, key=lambda o: -o.priority):
            e = o.evaluation
            writer.writerow({'id': o.id, 'type': o.type.value, 'action': o.action.value if o.action else '',
                             'priority': o.priority, 'score': '' if not e or e.score is None else e.score,
                             'confidence': e.confidence if e else '', 'risk': e.risk.level.value if e else '',
                             'prospect_domain': o.prospect_domain, 'prospect_url': o.prospect_url or '',
                             'target_page': o.match.page_url if o.match else '',
                             'match_similarity': o.match.similarity if o.match else '',
                             'contact_channel': (o.contact or {}).get('channel', ''),
                             'draft_writer': o.outreach.writer if o.outreach else '', 'sources': ' | '.join(o.sources),
                             'reasons': ' | '.join(o.action_reasons), 'missing_data': ' | '.join(e.missing_data if e else [])})
        path.write_text(buffer.getvalue())
        return str(path)

    @staticmethod
    def summary(state):
        opportunities = state.get('opportunities') or []
        profile = state.get('profile')
        discovery = state.get('discovery') or {}
        ranked = sorted((o for o in opportunities if o.action and o.action.value != 'rejected'), key=lambda o: -o.priority)
        return {
            'schema': OFFPAGE_REPORT_SCHEMA, 'generated_at': state.get('generated_at'),
            'client': {'domain': profile.domain if profile else None, 'brand': profile.brand if profile else None,
                       'site_type': profile.site_type if profile else None},
            'data_sources': state.get('data_sources') or {},
            'unavailable_sources': discovery.get('unavailable') or {},
            'opportunities': len(opportunities),
            'by_type': dict(Counter(o.type.value for o in opportunities)),
            'by_action': dict(Counter(o.action.value for o in opportunities if o.action)),
            'by_risk': dict(Counter(o.evaluation.risk.level.value for o in opportunities if o.evaluation)),
            'deduplication': state.get('dedupe_stats') or {},
            'drafts_prepared': state.get('drafts_written', 0),
            'draft_failures': state.get('draft_failures') or [],
            'top_opportunities': [short_row(o) for o in ranked[:TOP_OPPORTUNITIES]],
            'ledger': {'path': ledger_path_for_report(state), 'by_status': state.get('ledger_counts') or {},
                       'changes': state.get('ledger_changes') or {}},
            'monitoring_events': len(state.get('monitoring_events') or []),
            'measurement_funnel': (state.get('measurement') or {}).get('funnel'),
            'budgets_used': discovery.get('budgets_used') or {},
            'warnings': list(state.get('warnings') or []),
            'errors': list(state.get('errors') or []) + list(discovery.get('errors') or []),
            'approval_required': 'Nothing was sent or submitted. Every outreach draft needs `approve` and `send --confirm`.',
        }

    @staticmethod
    def summary_markdown(summary):
        lines = ['# Off-page SEO summary', '',
                 (f"Client: `{summary['client']['domain']}` ({summary['client']['brand'] or 'brand unknown'}, "
                 f"{summary['client']['site_type']}) | generated {summary['generated_at']}"), '',
                 '> ' + summary['approval_required'], '']
        for warning in summary['warnings']:
            lines.append('> Warning: ' + warning)
        if summary['unavailable_sources']:
            lines += ['', '## Data sources not used', '']
            lines += [f'- `{k}`: {v}' for k, v in sorted(summary['unavailable_sources'].items())]
        lines += ['', '## Opportunities', '', (f"{summary['opportunities']} after deduplication "
                  f"({summary['deduplication'].get('merged', 0)} duplicates merged); {summary['drafts_prepared']} drafts prepared."), '',
                  '| action | count |', '| --- | --- |']
        lines += [f'| {k} | {v} |' for k, v in sorted(summary['by_action'].items())]
        lines += ['', '| type | count |', '| --- | --- |']
        lines += [f'| {k} | {v} |' for k, v in sorted(summary['by_type'].items())]
        if summary['top_opportunities']:
            lines += ['', '## Top opportunities', '', '| priority | type | action | score | risk | prospect | next step |',
                      '| --- | --- | --- | --- | --- | --- | --- |']
            for row in summary['top_opportunities']:
                lines.append(f"| {row['priority']} | {row['type']} | {row['action']} | {row['score']} | {row['risk']} | "
                             f"{row['prospect']} | {row['next_step'][:120]} |")
        funnel = summary.get('measurement_funnel') or {}
        if funnel:
            lines += ['', '## Ledger funnel (internal records)', '']
            lines += [f'- {k.replace("_", " ")}: {v}' for k, v in funnel.items() if k not in ('source', 'by_status')]
        if summary['errors']:
            lines += ['', '## Errors (the run continued)', ''] + [f'- {e}' for e in summary['errors'][:30]]
        lines += ['', ('Scores are prioritisation heuristics, not Google ranking factors. Only live-verified links count as '
                  'acquired. See opportunities.json for the evidence behind every number.'), '']
        return '\n'.join(lines)
