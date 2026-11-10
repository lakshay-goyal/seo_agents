"""OnpageReportIntegrityEvaluator: is seo_reports/onpage/ complete and are its change proposals well formed?

Step 5 writes index.json (one row per page, with the status of every check), site.json (site-wide changes) and
pages/<id>.json (the change proposals after the QA check removed duplicates). Checked:

    the folder         index.json and site.json parse; the index lists at least one page
    each page row      its page file exists and parses, describes the same page id, and that page exists in the
                       exploration site model (a proposal for a page exploration never found cannot be applied)
    each proposal      has an id, a field, an allowed `op` and `status`; is not a no-op (`current` equal to `value` for
                       an op that replaces a value; a tag change such as h1 -> h2 keeps its text and is not a no-op)
    no duplicates      after QA consolidation (change_proposals/change_operations.py `consolidate`) a page has no two
                       proposals with the same id, and no two with the same `dedup_key` unless they name each other in
                       `conflicts_with`; every id in `conflicts_with` exists on the page
    check statuses     every check of the run order reports done / skipped / failed for every page

How MANY checks failed is judged separately by onpage_check_completion.
"""

from collections import Counter

from seo_agents.agent_evaluation.evaluation_domain_models import SEVERITY_CRITICAL
from seo_agents.agent_evaluation.report_output_evaluators.base_report_output_evaluator import ReportOutputEvaluator
from seo_agents.agent_evaluation.report_output_evaluators.report_content_readers import (exploration_page_urls,
                                                                                         page_changes)
from seo_agents.agent_evaluation.report_output_evaluators.report_evaluator_helpers import (CheckTally, as_dict, as_list,
                                                                                           counted, read_json_object,
                                                                                           short_text, text_of)
from seo_agents.agent_evaluation.report_output_evaluators.report_file_locations import (ONPAGE_CHANGE_OPERATIONS,
                                                                                        ONPAGE_CHANGE_STATUSES,
                                                                                        ONPAGE_CHECK_RUN_ORDER,
                                                                                        ONPAGE_CHECK_STATUSES,
                                                                                        ONPAGE_FOLDER, ONPAGE_INDEX,
                                                                                        ONPAGE_SITE,
                                                                                        ONPAGE_VALUE_REPLACING_OPERATIONS,
                                                                                        STEP_ONPAGE)

EMPTY_OUTPUT_SUGGESTION = ('The on-page step reported success without usable proposals. Check that exploration selected '
                           'pages (SEO_ONPAGE_MAX_PAGES, --pages) and that the write node ran; an empty onpage/ folder '
                           'after a successful step means the reviewer gets a PR with nothing to review.')
RERUN_SUGGESTION = 'Re-run the on-page step: a report that does not parse was cut off while it was written.'


class OnpageReportIntegrityEvaluator(ReportOutputEvaluator):
    name = 'onpage_report_integrity'
    stage = STEP_ONPAGE
    pipeline_step = STEP_ONPAGE
    output_folder = ONPAGE_FOLDER
    how_to_fix = ('The on-page reports are written by OnpageReportWriter from the result of the qa check. Start at the '
                  'check named in the finding (seo_optimization/) and at change_operations.consolidate.')
    description = ('The on-page folder has its index, site file and one file per page; every proposal targets a page '
                   'exploration found, is not a no-op and is not duplicated; every check reports a status per page.')

    def evaluate(self, run):
        tally = CheckTally()
        index = self.check_index(run, tally)
        rows = [row for row in as_list(as_dict(index).get('pages')) if isinstance(row, dict)]
        known_pages, exploration_problem = exploration_page_urls(run)
        check_names = self.check_names_of_this_run(index)
        proposals = 0
        for row in rows:
            page_id = text_of(row.get('id'))
            record = self.check_page_file(run, tally, row, page_id)
            if not exploration_problem:
                tally.check(page_id in known_pages, 'on-page proposals target page ' + page_id + ', which is not in the '
                            'exploration site model', evidence={'file': ONPAGE_INDEX, 'page': page_id, 'url': row.get('url')},
                            suggestion='Proposals for a page exploration did not find cannot be applied; the on-page '
                                       'folder is probably left over from an earlier run of another commit.')
            self.check_statuses(tally, row, page_id, check_names)
            if record is not None:
                changes = page_changes(record)
                proposals += len(changes)
                self.check_proposals(tally, page_id, changes)
        details = {'pages': len(rows), 'proposals': proposals, 'checks_per_page': len(check_names)}
        return self.verdict(
            tally, details=details,
            passed_summary=('the on-page reports are complete: ' + counted(len(rows), 'page') + ', '
                            + counted(proposals, 'well-formed proposal')),
            failed_summary=(counted(tally.failed, 'on-page report check') + ' failed over ' + counted(len(rows), 'page')
                            + ' and ' + counted(proposals, 'proposal')))

    # ------------------------------------------------------------------ the folder
    @staticmethod
    def check_index(run, tally):
        """index.json and site.json parse and the index lists pages. Returns the index (None when unusable)."""
        index, problem = read_json_object(run, ONPAGE_INDEX)
        tally.check(problem is None, ONPAGE_INDEX + ' is not usable: ' + str(problem), evidence=ONPAGE_INDEX,
                    severity=SEVERITY_CRITICAL, suggestion=EMPTY_OUTPUT_SUGGESTION)
        if index is not None:
            tally.check(bool(as_list(index.get('pages'))), ONPAGE_INDEX + ' lists no pages: there are no proposals to review',
                        evidence=ONPAGE_INDEX, severity=SEVERITY_CRITICAL, suggestion=EMPTY_OUTPUT_SUGGESTION)
        site_problem = read_json_object(run, ONPAGE_SITE)[1]
        tally.check(site_problem is None, ONPAGE_SITE + ' is not usable: ' + str(site_problem), evidence=ONPAGE_SITE,
                    suggestion=RERUN_SUGGESTION)
        return index

    @staticmethod
    def check_names_of_this_run(index):
        """The checks this run declares in index.json `checklist` (the report is the authority when a check was added
        to the stage); the run order repeated in report_file_locations.py when the report does not say."""
        declared = [text_of(as_dict(item).get('check')) for item in as_list(as_dict(index).get('checklist'))]
        declared = [name for name in declared if name]
        return declared or list(ONPAGE_CHECK_RUN_ORDER)

    @staticmethod
    def check_page_file(run, tally, row, page_id):
        """One item per index row: its page file is readable and describes the same page. Returns the record."""
        relative_path = ONPAGE_FOLDER + '/' + (text_of(row.get('file')) or 'pages/' + page_id + '.json')
        record, problem = read_json_object(run, relative_path)
        if not tally.check(problem is None, 'page ' + page_id + ' has no usable on-page file: ' + str(problem),
                           evidence=relative_path, suggestion=RERUN_SUGGESTION):
            return None
        tally.check(record.get('id') == page_id, relative_path + ' describes page ' + short_text(record.get('id'), 40)
                    + ', the index row says ' + page_id, evidence=relative_path)
        return record

    # ------------------------------------------------------------------ check statuses
    @staticmethod
    def check_statuses(tally, row, page_id, check_names):
        """One item per (page, check): the index row holds done / skipped / failed for it."""
        statuses = as_dict(row.get('checks'))
        for name in check_names:
            tally.check(statuses.get(name) in ONPAGE_CHECK_STATUSES,
                        'check ' + name + ' reports no valid status for page ' + page_id + ': '
                        + short_text(statuses.get(name), 40),
                        evidence={'file': ONPAGE_INDEX, 'page': page_id, 'check': name},
                        suggestion='A check without a status never ran for that page; look for the node of that check '
                                   'in the run log (workflow_node spans of stage onpage).')

    # ------------------------------------------------------------------ proposals
    def check_proposals(self, tally, page_id, changes):
        ids = Counter(text_of(change.get('id')) for change in changes)
        for change in changes:
            self.check_one_proposal(tally, page_id, change, ids)
        self.check_no_undeclared_duplicates(tally, page_id, changes)

    @staticmethod
    def check_one_proposal(tally, page_id, change, ids):
        """One item per proposal: every part holds (the finding lists all problems of the proposal)."""
        change_id = text_of(change.get('id'))
        problems = []
        if not change_id:
            problems.append('no id')
        elif ids[change_id] > 1:
            problems.append('id used by ' + str(ids[change_id]) + ' proposals')
        if not text_of(change.get('field')):
            problems.append('no field')
        if change.get('op') not in ONPAGE_CHANGE_OPERATIONS:
            problems.append('op ' + short_text(change.get('op'), 30) + ' is not allowed')
        if change.get('status') not in ONPAGE_CHANGE_STATUSES:
            problems.append('status ' + short_text(change.get('status'), 30) + ' is not allowed')
        changes_the_tag = change.get('tag_from') != change.get('tag_to')   # e.g. h1 -> h2 with the same text
        if (change.get('op') in ONPAGE_VALUE_REPLACING_OPERATIONS and change.get('current') is not None
                and change.get('current') == change.get('value') and not changes_the_tag):
            problems.append('no-op: the proposed value equals the current value')
        unknown = [other for other in as_list(change.get('conflicts_with')) if other not in ids]
        if unknown:
            problems.append('conflicts_with names proposals that are not on the page: ' + ', '.join(map(str, unknown[:3])))
        tally.check(not problems, 'proposal ' + (change_id or '(no id)') + ' on page ' + page_id + ': ' + '; '.join(problems),
                    evidence={'page': page_id, 'id': change_id, 'field': change.get('field'), 'check': change.get('check'),
                              'current': short_text(change.get('current'), 80), 'value': short_text(change.get('value'), 80)},
                    suggestion='A malformed, no-op or dangling proposal wastes the reviewer\'s time; look at the check named '
                               'in the finding and at change_operations.consolidate.')

    @staticmethod
    def check_no_undeclared_duplicates(tally, page_id, changes):
        """One item per dedup_key: one proposal has it, or the proposals that share it declare the conflict."""
        by_key = {}
        for change in changes:
            if text_of(change.get('dedup_key')):
                by_key.setdefault(change['dedup_key'], []).append(change)
        for key, group in by_key.items():
            ids = [text_of(change.get('id')) for change in group]
            # consolidate() keeps the first proposal and makes every later one name it in conflicts_with
            naming_another = sum(1 for change in group if any(other in as_list(change.get('conflicts_with'))
                                                              for other in ids if other != change.get('id')))
            tally.check(len(group) == 1 or naming_another >= len(group) - 1,
                        counted(len(group), 'proposal') + ' on page ' + page_id + ' target the same place (' + key
                        + ') without declaring a conflict', evidence={'page': page_id, 'dedup_key': key, 'ids': ids},
                        suggestion='QA consolidation keeps one proposal per target; duplicates mean a check added '
                                   'proposals after the qa check, or two runs were merged into one folder.')
