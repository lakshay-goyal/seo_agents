"""OnpageCheckCompletionEvaluator: how many of the on-page checks actually finished?

The on-page step runs 21 checks for every page. A check that raises marks only that page / check `failed`, the
checks that depend on it are `skipped`, and the step still reports success. So a run can "succeed" while the check
that writes the title and the direct answer failed on every page. index.json holds the status of every check per
page; this evaluator reads that table.

    score      1 - (failed cells / all cells), a cell being one check on one page
    failed     when more than MAX_FAILED_CHECK_SHARE of the cells failed, OR one check failed on EVERY page (a
               systematic failure, not an unlucky page), OR the final `qa` check did not finish on some page (it
               builds the change lists, so that page has no reviewed proposals)
    passed     otherwise; single failed cells are still listed as findings with the error the check recorded

Skipped when index.json is unusable or lists no pages: onpage_report_integrity reports that.
"""

from seo_agents.agent_evaluation.evaluation_domain_models import SEVERITY_INFO, SEVERITY_WARNING
from seo_agents.agent_evaluation.report_output_evaluators.base_report_output_evaluator import ReportOutputEvaluator
from seo_agents.agent_evaluation.report_output_evaluators.report_evaluator_helpers import (MAX_FINDINGS_PER_EVALUATOR,
                                                                                           as_dict, as_list, counted,
                                                                                           read_json_object, short_text,
                                                                                           text_of)
from seo_agents.agent_evaluation.report_output_evaluators.report_file_locations import (ONPAGE_FOLDER, ONPAGE_INDEX,
                                                                                        ONPAGE_QA_CHECK_NAME,
                                                                                        STEP_ONPAGE)

# One failed check in ten is tolerated: model-written checks do fail on single pages. A judgement call; raise or
# lower it here.
MAX_FAILED_CHECK_SHARE = 0.10
STATUS_FAILED = 'failed'
STATUS_DONE = 'done'


class OnpageCheckCompletionEvaluator(ReportOutputEvaluator):
    name = 'onpage_check_completion'
    stage = STEP_ONPAGE
    pipeline_step = STEP_ONPAGE
    output_folder = ONPAGE_FOLDER
    description = ('The on-page checks finished: few (page, check) cells failed, no check failed on every page, and the '
                   'final qa check finished for every page.')

    def not_applicable_reason(self, run):
        reason = super().not_applicable_reason(run)
        if reason:
            return reason
        if not self.page_rows(run):
            return 'no page rows in ' + ONPAGE_INDEX + ' (onpage_report_integrity reports it)'
        return None

    def evaluate(self, run):
        rows = self.page_rows(run)
        cells = [(text_of(row.get('id')), name, status) for row in rows
                 for name, status in as_dict(row.get('checks')).items()]
        failed = [(page_id, name) for page_id, name, status in cells if status == STATUS_FAILED]
        share = len(failed) / len(cells) if cells else 0.0
        failed_everywhere = sorted(name for name in {name for _, name in failed}
                                   if sum(1 for _, other in failed if other == name) == len(rows))
        qa_unfinished = [text_of(row.get('id')) for row in rows
                         if as_dict(row.get('checks')).get(ONPAGE_QA_CHECK_NAME) != STATUS_DONE]
        problems = []
        if share > MAX_FAILED_CHECK_SHARE:
            problems.append(f'{share:.0%} of the checks failed (limit {MAX_FAILED_CHECK_SHARE:.0%})')
        if failed_everywhere:
            problems.append('failed on every page: ' + ', '.join(failed_everywhere))
        if qa_unfinished:
            problems.append('the qa check did not finish for ' + counted(len(qa_unfinished), 'page'))
        severity = SEVERITY_WARNING if problems else SEVERITY_INFO
        findings = [self.finding('check ' + name + ' failed for page ' + page_id, severity=severity,
                                 evidence={'page': page_id, 'check': name, 'errors': self.recorded_errors(run, page_id, name)})
                    for page_id, name in failed[:MAX_FINDINGS_PER_EVALUATOR]]
        details = {'pages': len(rows), 'cells': len(cells), 'failed_cells': len(failed), 'failed_share': round(share, 3),
                   'checks_failed_on_every_page': failed_everywhere, 'pages_without_qa': qa_unfinished}
        if problems:
            return self.failed('on-page checks did not finish: ' + '; '.join(problems), score=1.0 - share, findings=findings,
                               details=details, suggestions=self.suggestions_for(failed_everywhere, qa_unfinished))
        return self.passed(counted(len(cells) - len(failed), 'check') + ' of ' + str(len(cells)) + ' finished over '
                           + counted(len(rows), 'page'), score=1.0 - share, findings=findings, details=details)

    @staticmethod
    def page_rows(run):
        index = as_dict(read_json_object(run, ONPAGE_INDEX)[0])
        return [row for row in as_list(index.get('pages')) if isinstance(row, dict)]

    @staticmethod
    def recorded_errors(run, page_id, check_name):
        """The first errors the check recorded in onpage/pages/<id>.json `checks.<name>.errors` (why it failed)."""
        record = as_dict(read_json_object(run, ONPAGE_FOLDER + '/pages/' + page_id + '.json')[0])
        errors = as_list(as_dict(as_dict(record.get('checks')).get(check_name)).get('errors'))
        return [short_text(error, 200) for error in errors[:2]]

    @staticmethod
    def suggestions_for(failed_everywhere, qa_unfinished):
        suggestions = []
        if failed_everywhere:
            suggestions.append('The check(s) ' + ', '.join(failed_everywhere) + ' failed on every page: that is a rule the '
                               'model cannot satisfy or a bug in the check, not bad luck. Read the recorded errors in the '
                               'findings, then the validator and the SKILL.md prompt of that check.')
        if qa_unfinished:
            suggestions.append('The qa check builds the final change lists; pages without it have no consolidated '
                               'proposals. Look at the qa node of those pages in the run log.')
        return suggestions or ['Too many checks failed; group the recorded errors in the findings by check to find the '
                               'common cause (model output rejected by a validator, missing page facts, a timeout).']
