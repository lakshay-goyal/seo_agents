"""OffpageReportIntegrityEvaluator: is the list of link opportunities consistent and backed by evidence?

Step 6 writes seo_reports/offpage/: opportunities.json (every prospect with its evidence, factor scores, risk and
action), summary.json, competitors.json, the drafts and the ledger. Checked:

    the files          summary.json and opportunities.json parse (an EMPTY list is fine: without search results
                       there may be nothing to propose, and the summary says which sources were unavailable)
    no duplicates      ids are unique, and no two opportunities of the same type point at the same prospect
                       (opportunity_deduplicator.py: the same page found by two different strategies is allowed)
    values in range    score 0..100 or unknown, confidence / factor values / match similarity 0..1, priority >= 0,
                       risk level and action from the allowed sets
    evidence           every opportunity that is not rejected has evidence, each item names its source and kind, and
                       an `observed` fact says when it was retrieved
    sensible targets   the prospect is not the client's own site; a ready_for_outreach prospect is not a competitor
    the files agree    summary count = opportunities; one draft file per message draft; every opportunity has a
                       ledger entry (when a ledger was written)
"""

from collections import Counter
from urllib.parse import urlsplit

from seo_agents.agent_evaluation.evaluation_domain_models import SEVERITY_CRITICAL
from seo_agents.agent_evaluation.report_output_evaluators.base_report_output_evaluator import ReportOutputEvaluator
from seo_agents.agent_evaluation.report_output_evaluators.report_content_readers import (ledger_entries,
                                                                                         offpage_opportunities)
from seo_agents.agent_evaluation.report_output_evaluators.report_evaluator_helpers import (CheckTally, as_dict, as_list,
                                                                                           counted, host_of,
                                                                                           number_or_none,
                                                                                           number_out_of_range,
                                                                                           range_text, read_json_object,
                                                                                           short_text, text_of)
from seo_agents.agent_evaluation.report_output_evaluators.report_file_locations import (
    ACTION_CATEGORIES, ACTION_READY_FOR_OUTREACH, ACTION_REJECTED, MANUAL_TASK_CHANNEL, OFFPAGE_COMPETITORS,
    OFFPAGE_FOLDER, OFFPAGE_LEDGER, OFFPAGE_OPPORTUNITIES, OFFPAGE_OUTREACH_DRAFTS_GLOB, OFFPAGE_SUMMARY,
    OPPORTUNITY_SCORE_RANGE, RISK_LEVELS, STEP_OFFPAGE, UNIT_RANGE)

EMPTY_OUTPUT_SUGGESTION = ('The off-page step reported success without its reports. Check the write node of the off-page '
                           'workflow in the run log and whether SEO_OFFPAGE_* settings redirected the output.')
OBSERVED_EVIDENCE_KIND = 'observed'


class OffpageReportIntegrityEvaluator(ReportOutputEvaluator):
    name = 'offpage_report_integrity'
    stage = STEP_OFFPAGE
    pipeline_step = STEP_OFFPAGE
    output_folder = OFFPAGE_FOLDER
    how_to_fix = ('The off-page reports are written by OffPageReportWriter from the opportunities the nodes produced. '
                  'Start at the step that fills the value named in the finding (one method per node in '
                  'off_page_seo/off_page_seo_workflow.py).')
    description = ('The off-page opportunities are deduplicated, scored inside their ranges, backed by evidence, never '
                   'the client\'s own site or a competitor, and consistent with the summary, the drafts and the ledger.')

    def evaluate(self, run):
        tally = CheckTally()
        summary = self.readable_report(run, tally, OFFPAGE_SUMMARY)
        opportunities, problem = offpage_opportunities(run)
        tally.check(problem is None, OFFPAGE_OPPORTUNITIES + ' is not usable: ' + str(problem), evidence=OFFPAGE_OPPORTUNITIES,
                    severity=SEVERITY_CRITICAL, suggestion=EMPTY_OUTPUT_SUGGESTION)
        own_host = host_of(as_dict(as_dict(summary).get('client')).get('domain'))
        competitor_hosts = self.competitor_hosts(run)
        self.check_no_duplicates(tally, opportunities)
        for opportunity in opportunities:
            self.check_opportunity(tally, opportunity, own_host, competitor_hosts)
        if problem is None:
            self.check_files_agree(run, tally, summary, opportunities)
        if problem is None and not opportunities:
            tally.note('no off-page opportunities were found', evidence={
                'file': OFFPAGE_SUMMARY, 'unavailable_sources': sorted(as_dict(as_dict(summary).get('unavailable_sources')))})
        details = {'opportunities': len(opportunities), 'client_domain': own_host,
                   'by_action': dict(Counter(text_of(o.get('action')) or 'none' for o in opportunities))}
        return self.verdict(
            tally, details=details,
            passed_summary='the off-page reports are consistent: ' + counted(len(opportunities), 'opportunity') + ' checked',
            failed_summary=(counted(tally.failed, 'off-page report check') + ' failed over '
                            + counted(len(opportunities), 'opportunity')))

    @staticmethod
    def readable_report(run, tally, relative_path):
        report, problem = read_json_object(run, relative_path)
        tally.check(problem is None, relative_path + ' is not usable: ' + str(problem), evidence=relative_path,
                    severity=SEVERITY_CRITICAL, suggestion=EMPTY_OUTPUT_SUGGESTION)
        return report

    @staticmethod
    def competitor_hosts(run):
        competitors = as_dict(read_json_object(run, OFFPAGE_COMPETITORS)[0])
        return {host_of(as_dict(item).get('domain')) for item in as_list(competitors.get('competitors'))} - {''}

    # ------------------------------------------------------------------ duplicates
    @staticmethod
    def prospect_identity(opportunity):
        """(type, host + path of the prospect page, or the host alone): what the stage deduplicates on
        (off_page_domain_models.py normalize_url_for_identity, simplified: no query string handling)."""
        url = text_of(opportunity.get('prospect_url'))
        try:
            path = urlsplit(url if '://' in url else 'https://' + url).path.rstrip('/') if url else ''
        except ValueError:
            path = ''
        host = host_of(url) or host_of(opportunity.get('prospect_domain'))
        return text_of(opportunity.get('type')), host + path, text_of(as_dict(opportunity.get('details')).get('broken_url'))

    def check_no_duplicates(self, tally, opportunities):
        """One item per distinct id and per distinct (type, prospect): exactly one opportunity has it."""
        for label, key_of in (('id', lambda o: text_of(o.get('id'))), ('prospect', self.prospect_identity)):
            for key, count in Counter(key_of(opportunity) for opportunity in opportunities).items():
                tally.check(count == 1,
                            counted(count, 'opportunity') + ' share the same ' + label + ': ' + short_text(key, 120),
                            evidence={'file': OFFPAGE_OPPORTUNITIES, label: key},
                            suggestion='The same prospect listed twice means two messages to one publisher; check '
                                       'OpportunityDeduplicator and whether opportunities were added after the '
                                       'deduplicate node.')

    # ------------------------------------------------------------------ one opportunity
    def check_opportunity(self, tally, opportunity, own_host, competitor_hosts):
        """One item per opportunity: every part holds (the finding lists all problems of the opportunity)."""
        evaluation = as_dict(opportunity.get('evaluation'))
        action = opportunity.get('action')
        prospect_host = host_of(opportunity.get('prospect_domain')) or host_of(opportunity.get('prospect_url'))
        problems = self.value_problems(opportunity, evaluation)
        if action != ACTION_REJECTED:
            problems += self.evidence_problems(opportunity)
            if own_host and (prospect_host == own_host or prospect_host.endswith('.' + own_host)):
                problems.append('the prospect is the client\'s own site (' + prospect_host + ')')
        if action == ACTION_READY_FOR_OUTREACH and prospect_host in competitor_hosts:
            problems.append('the prospect is a competitor (' + prospect_host + ')')
        tally.check(not problems, 'opportunity ' + text_of(opportunity.get('id')) + ' (' + prospect_host + '): '
                    + '; '.join(problems),
                    evidence={'file': OFFPAGE_OPPORTUNITIES, 'id': opportunity.get('id'), 'type': opportunity.get('type'),
                              'prospect': opportunity.get('prospect_url') or opportunity.get('prospect_domain'),
                              'action': action},
                    suggestion='Look at the node that fills the value named in the finding (evaluate / prioritize / '
                               'discover in off_page_seo/off_page_seo_workflow.py).')

    @staticmethod
    def value_problems(opportunity, evaluation):
        problems = []
        if opportunity.get('action') not in ACTION_CATEGORIES:
            problems.append('action ' + short_text(opportunity.get('action'), 40) + ' is not allowed')
        risk = as_dict(evaluation.get('risk')).get('level')
        if evaluation and risk not in RISK_LEVELS:
            problems.append('risk level ' + short_text(risk, 40) + ' is not allowed')
        ranged = [('score', evaluation.get('score'), OPPORTUNITY_SCORE_RANGE),
                  ('confidence', evaluation.get('confidence'), UNIT_RANGE),
                  ('match similarity', as_dict(opportunity.get('match')).get('similarity'), UNIT_RANGE),
                  ('priority', opportunity.get('priority'), (0, None))]
        ranged += [('factor ' + text_of(as_dict(factor).get('name')), as_dict(factor).get('value'), UNIT_RANGE)
                   for factor in as_list(evaluation.get('factors'))]
        for label, value, (low, high) in ranged:
            if value is not None and number_or_none(value) is None:
                problems.append(label + ' is not a number: ' + short_text(value, 30))
            elif number_out_of_range(value, low, high):
                problems.append(label + ' = ' + str(value) + ' is outside ' + range_text(low, high))
        return problems

    @staticmethod
    def evidence_problems(opportunity):
        evidence = [item for item in as_list(opportunity.get('evidence')) if isinstance(item, dict)]
        if not evidence:
            return ['no evidence supports it']
        problems = []
        if any(not text_of(item.get('source')) or not text_of(item.get('kind')) for item in evidence):
            problems.append('an evidence item has no source or kind')
        if any(item.get('kind') == OBSERVED_EVIDENCE_KIND and not text_of(item.get('retrieved_at')) for item in evidence):
            problems.append('an observed fact does not say when it was retrieved')
        return problems

    # ------------------------------------------------------------------ the files agree with each other
    @staticmethod
    def check_files_agree(run, tally, summary, opportunities):
        if summary is not None:
            tally.check(summary.get('opportunities') == len(opportunities),
                        OFFPAGE_SUMMARY + ' counts ' + short_text(summary.get('opportunities'), 20) + ' opportunities, '
                        + OFFPAGE_OPPORTUNITIES + ' holds ' + str(len(opportunities)),
                        evidence={'summary': summary.get('opportunities'), 'opportunities': len(opportunities)})
        drafts = {text_of(o.get('id')): as_dict(o.get('outreach')) for o in opportunities}
        with_message_draft = sorted(opportunity_id for opportunity_id, draft in drafts.items()
                                    if draft and draft.get('channel') != MANUAL_TASK_CHANNEL)
        draft_files = sorted(path.rsplit('/', 1)[-1][:-len('.json')] for path in run.report_files(OFFPAGE_OUTREACH_DRAFTS_GLOB))
        tally.check(with_message_draft == draft_files,
                    'the draft files in offpage/outreach/ do not match the opportunities that have a message draft',
                    evidence={'opportunities_with_draft': with_message_draft[:10], 'draft_files': draft_files[:10]},
                    suggestion='Drafts are rewritten from the current opportunities on every run; a mismatch means a stale '
                               'or hand-added draft file.')
        if run.report_exists(OFFPAGE_LEDGER):
            entries = ledger_entries(run)[0]
            missing = sorted(text_of(o.get('id')) for o in opportunities if text_of(o.get('id')) not in entries)
            tally.check(not missing, counted(len(missing), 'opportunity') + ' has no entry in ' + OFFPAGE_LEDGER
                        + ': ' + ', '.join(missing[:5]), evidence={'file': OFFPAGE_LEDGER, 'missing': missing[:10]},
                        suggestion='Every evaluated opportunity is upserted into the ledger; a missing entry cannot be '
                                   'approved, sent or monitored.')
