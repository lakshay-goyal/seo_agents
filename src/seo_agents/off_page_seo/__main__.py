"""CLI for step 6 (off-page SEO). The pipeline runs `run`; every other subcommand is a deliberate human action.

    python -m seo_agents.off_page_seo run <seo_reports> [--site-url URL] [--competitor DOMAIN ...] [--strategies a,b]
                                                        [--out DIR] [--ledger FILE]
    python -m seo_agents.off_page_seo list      [--ledger FILE] [--status STATUS]
    python -m seo_agents.off_page_seo show      <id> [--ledger FILE]
    python -m seo_agents.off_page_seo approve   <id> --by NAME [--note TEXT]
    python -m seo_agents.off_page_seo reject    <id> --by NAME --reason TEXT
    python -m seo_agents.off_page_seo edit      <id> --by NAME [--subject TEXT] [--body-file FILE]  (withdraws approval)
    python -m seo_agents.off_page_seo send      <id> [--follow-up] [--smtp] --confirm      (approval gate enforced)
    python -m seo_agents.off_page_seo mark-sent <id> --channel contact_form|submission_guidelines|email --confirm
    python -m seo_agents.off_page_seo respond   <id> --kind positive|negative|neutral|opt_out [--note TEXT]
    python -m seo_agents.off_page_seo placement <id> --url PAGE_URL [--target URL]
    python -m seo_agents.off_page_seo monitor   <seo_reports> [--site-url URL] [--ledger FILE]

The ledger defaults to SEO_OFFPAGE_LEDGER or seo_reports/offpage/ledger.json. `send` writes an .eml file to
seo_reports/offpage/outbox/ unless --smtp is given AND SEO_OFFPAGE_SEND_ENABLED=1 with SMTP settings.

`run` and `monitor` execute the workflow, so they run inside one observed run (agent_observability): a single-stage
run also writes an agent run folder (and a Langfuse trace when Langfuse is configured). The human actions do not.
"""

import argparse
import json
from pathlib import Path

from seo_agents.utils.env_config import drop_blank_env, load_env_files
from seo_agents.shared.errors.error_reporting import exit_on_error
from seo_agents.shared.errors.exceptions import ConfigurationError
from seo_agents.shared.workflow_support.step_logger import log
from seo_agents.utils.config import setting_text

MODEL_SETTINGS = ('OPENROUTER_SMALL_MODEL', 'OPENROUTER_MID_MODEL', 'OPENROUTER_MODEL', 'SEO_OFFPAGE_TIER')
DEFAULT_LEDGER = 'seo_reports/offpage/ledger.json'
RUN_NAME = 'off_page_seo cli'
WORKFLOW_COMMANDS = ('run', 'monitor')   # the subcommands that execute the workflow (and are logged as a run)


def parse_args(argv=None):
    parser = argparse.ArgumentParser(prog='python -m seo_agents.off_page_seo')
    commands = parser.add_subparsers(dest='command', required=True)
    run = commands.add_parser('run', help='discover, evaluate, prepare drafts, monitor and measure')
    run.add_argument('reports_dir')
    run.add_argument('--site-url')
    run.add_argument('--competitor', action='append', default=[], help='business competitor domain (repeatable)')
    run.add_argument('--strategies', help='comma-separated strategy names (default: all)')
    run.add_argument('--out')
    run.add_argument('--ledger')
    monitor = commands.add_parser('monitor', help='only re-check tracked placements and measure')
    monitor.add_argument('reports_dir')
    monitor.add_argument('--site-url')
    monitor.add_argument('--out')
    monitor.add_argument('--ledger')
    for name in ('list', 'show', 'approve', 'reject', 'edit', 'send', 'mark-sent', 'respond', 'placement'):
        sub = commands.add_parser(name)
        sub.add_argument('--ledger')
        if name != 'list':
            sub.add_argument('id')
        if name == 'list':
            sub.add_argument('--status')
        if name in ('approve', 'reject', 'edit'):
            sub.add_argument('--by', required=True)
        if name == 'edit':
            sub.add_argument('--subject')
            sub.add_argument('--body-file', help='text file with the new message body')
        if name == 'approve':
            sub.add_argument('--note', default='')
        if name == 'reject':
            sub.add_argument('--reason', required=True)
        if name in ('send', 'mark-sent'):
            sub.add_argument('--confirm', action='store_true', help='required: you reviewed the message and want it sent')
        if name == 'send':
            sub.add_argument('--follow-up', action='store_true')
            sub.add_argument('--smtp', action='store_true', help='send through SMTP (needs SEO_OFFPAGE_SEND_ENABLED=1)')
        if name == 'mark-sent':
            sub.add_argument('--channel', required=True, choices=('contact_form', 'submission_guidelines', 'email'))
        if name == 'respond':
            sub.add_argument('--kind', required=True, choices=('positive', 'negative', 'neutral', 'opt_out'))
            sub.add_argument('--note', default='')
        if name == 'placement':
            sub.add_argument('--url', required=True)
            sub.add_argument('--target')
    return parser.parse_args(argv)


def ledger_from(args):
    from seo_agents.off_page_seo.outreach_ledger.outreach_ledger import OutreachLedger
    return OutreachLedger(args.ledger or setting_text('SEO_OFFPAGE_LEDGER') or DEFAULT_LEDGER)


def run_human_action(args):
    from seo_agents.off_page_seo.off_page_seo_settings import OffPageSettings
    from seo_agents.off_page_seo.outreach_ledger.outreach_execution_gate import OutreachBlocked, OutreachExecutionGate
    from seo_agents.off_page_seo.outreach_ledger.outreach_ledger import LedgerTransitionError
    from seo_agents.off_page_seo.outreach_ledger.outreach_senders import OutboxFileOutreachSender, SmtpOutreachSender
    from seo_agents.off_page_seo.outreach_ledger.outreach_status_transitions import HUMAN
    ledger = ledger_from(args)
    if args.command == 'list':
        for entry in sorted(ledger.entries.values(), key=lambda e: -((e.get('snapshot') or {}).get('priority') or 0)):
            if args.status and entry['status'] != args.status:
                continue
            snap = entry.get('snapshot') or {}
            print(f"{entry['id']}  {entry['status']:<20} {snap.get('type', ''):<24} {snap.get('action') or '':<34} "
                  f"{snap.get('prospect_url') or snap.get('prospect_domain')}")
        return
    if args.command == 'show':
        print(json.dumps(ledger.entry(args.id), indent=2, ensure_ascii=False))
        return
    try:
        if args.command == 'approve':
            ledger.approve(args.id, args.by, args.note)
        elif args.command == 'reject':
            ledger.reject(args.id, args.by, args.reason)
        elif args.command == 'edit':
            body = Path(args.body_file).read_text() if args.body_file else None
            ledger.edit_draft(args.id, args.by, subject=args.subject, body=body)
        elif args.command == 'send':
            gate = OutreachExecutionGate(ledger, OffPageSettings.from_env())
            with exit_on_error(ConfigurationError):
                sender = SmtpOutreachSender.from_env() if args.smtp else OutboxFileOutreachSender(
                    Path(ledger.path).parent / 'outbox')
            result = gate.send(args.id, sender, kind='follow_up' if args.follow_up else 'initial', confirm=args.confirm)
            log('sent via ' + result['delivered_by'] + (' -> ' + result['path'] if result.get('path') else ''))
        elif args.command == 'mark-sent':
            if not args.confirm:
                raise OutreachBlocked('pass --confirm after you sent the message yourself')
            entry = ledger.entry(args.id)
            gate = OutreachExecutionGate(ledger, OffPageSettings.from_env())
            # G2 (email only) and the sender-identity part of G4 do not apply to a message a person sent by hand;
            # G6 is what mark-sent resolves (an interrupted tool send is recorded here, once)
            blocked = [r for r in gate.blocking_reasons(args.id) if r.startswith(('G1', 'G3', 'G5'))
                       or 'placeholder' in r]
            if blocked:
                raise OutreachBlocked(' | '.join(blocked))
            ledger.record_send(args.id, kind='initial', channel=args.channel,
                               route=(entry.get('draft') or {}).get('contact_route'), delivered_by='manual')
        elif args.command == 'respond':
            ledger.record_response(args.id, args.kind, args.note)
        elif args.command == 'placement':
            ledger.report_placement(args.id, args.url, args.target)
    except (LedgerTransitionError, OutreachBlocked, KeyError) as error:
        raise SystemExit(str(error)) from None
    ledger.save()
    log(f'{args.command} ({HUMAN} action): {args.id} is now {ledger.entry(args.id)["status"]}')


def run_workflow_command(args):
    """`run` or `monitor`: execute the off-page workflow and log one summary line."""
    from seo_agents.off_page_seo.off_page_seo_workflow import OffPageSeoWorkflow
    if args.command == 'run':
        strategies = [s for s in (args.strategies or setting_text('SEO_OFFPAGE_STRATEGIES') or '').split(',') if s.strip()]
        state = OffPageSeoWorkflow().run(args.reports_dir, out_dir=args.out, site_url=args.site_url,
                                         competitors=args.competitor, strategies=strategies, ledger_path=args.ledger)
        log('off-page output: ' + str((state.get('written') or {}).get('out_dir')))
    else:
        state = OffPageSeoWorkflow().run_monitoring(args.reports_dir, out_dir=args.out, site_url=args.site_url,
                                                    ledger_path=args.ledger)
        log('off-page monitoring: ' + str(len(state['monitoring_events'])) + ' placement checks')


def main(argv=None):
    args = parse_args(argv)
    load_env_files()
    drop_blank_env(names=MODEL_SETTINGS)
    if args.command not in WORKFLOW_COMMANDS:
        run_human_action(args)
        return
    from seo_agents.agent_observability.agent_run_observability import AgentRunObservability
    run_attributes = {'command': args.command, 'reports_dir': str(args.reports_dir), 'site_url': args.site_url}
    with AgentRunObservability().observed_run(RUN_NAME, phase='cli', attributes=run_attributes):
        run_workflow_command(args)


if __name__ == '__main__':
    main()
