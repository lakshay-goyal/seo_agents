"""KeywordReportIntegrityEvaluator: do the keyword reports keep their own contract?

Step 4 writes seo_reports/keywords/: keyword_map.json (one PageKeywordPlan per page: the on-page stage's input),
keyword_research.csv (every candidate, one row each), pages/<id>.json (the audit trail) and summary.json. Checked:

    keyword_map.json   parses, has the schema version, has at least one page plan and at least one primary keyword
    each page plan     page_id matches its key; URL present; status / intent from the allowed sets; keyword slots are
                       lists of non-empty strings; no keyword twice on the page; a plan WITHOUT a primary keyword says
                       why through its status (partial / failed), never `complete`
    each page audit    every researched page has a plan in the map, or its loop recorded the error that prevented one
    each CSV row       keyword not empty; final_status / decision from the allowed sets; one row per keyword per page;
                       metrics inside their range (no negative volume, difficulty 0..100, shares 0..1, ...)
    the files agree    summary.json counts = CSV rows; every plan's primary keyword is a CSV row with final_status
                       `primary` on that page

An unknown metric is an empty CSV cell (never 0), so empty cells are skipped by the range check.
"""

from collections import Counter

from seo_agents.agent_evaluation.evaluation_domain_models import SEVERITY_CRITICAL
from seo_agents.agent_evaluation.report_output_evaluators.base_report_output_evaluator import ReportOutputEvaluator
from seo_agents.agent_evaluation.report_output_evaluators.report_evaluator_helpers import (CheckTally, as_dict, as_list,
                                                                                           counted, normalised_keyword,
                                                                                           number_or_none,
                                                                                           number_out_of_range,
                                                                                           range_text, read_csv_rows,
                                                                                           read_json_object, short_text,
                                                                                           text_of)
from seo_agents.agent_evaluation.report_output_evaluators.report_file_locations import (KEYWORD_CSV, KEYWORD_DECISIONS,
                                                                                        KEYWORD_FACTOR_COLUMN_PREFIX,
                                                                                        KEYWORD_FACTOR_RANGE,
                                                                                        KEYWORD_FINAL_STATUSES,
                                                                                        KEYWORD_INTENTS, KEYWORD_MAP,
                                                                                        KEYWORD_METRIC_RANGES,
                                                                                        KEYWORD_PAGE_AUDITS_GLOB,
                                                                                        KEYWORD_PLAN_SLOTS,
                                                                                        KEYWORD_PLAN_STATUSES,
                                                                                        KEYWORD_RESEARCH_SCHEMA_VERSION,
                                                                                        KEYWORD_SUMMARY, KEYWORDS_FOLDER,
                                                                                        STEP_KEYWORDS)

REQUIRED_CSV_COLUMNS = ('page_id', 'keyword', 'decision', 'final_status')
PRIMARY_STATUS = 'primary'
COMPLETE_STATUS = 'complete'
RERUN_SUGGESTION = 'Re-run keyword research: a keyword report that does not parse was cut off while it was written.'
NO_PLANS_SUGGESTION = ('Keyword research reported success without a usable page plan. Check keywords/summary.json '
                       '(`page_errors`, `stop_reasons`, `warnings`) and whether exploration selected any page.')


class KeywordReportIntegrityEvaluator(ReportOutputEvaluator):
    name = 'keyword_report_integrity'
    stage = STEP_KEYWORDS
    pipeline_step = STEP_KEYWORDS
    output_folder = KEYWORDS_FOLDER
    how_to_fix = ('The keyword reports are all written by KeywordReportWriter from one mapping result. A broken contract '
                  'means a value reached the writer without validation, or a file was changed after the run: start at '
                  'the node that fills the value named in the finding (keyword_research/keyword_research_nodes/).')
    description = ('keyword_map.json, the CSV and the per-page audits parse and keep their contract: allowed statuses, '
                   'metrics in range, no empty or duplicate keywords, a plan or a reason for every page, matching counts.')

    def evaluate(self, run):
        tally = CheckTally()
        plans = self.check_keyword_map(run, tally)
        for page_id, plan in plans.items():
            self.check_plan(tally, page_id, plan)
        self.check_page_audits(run, tally, plans)
        rows = self.check_csv(run, tally)
        self.check_files_agree(run, tally, plans, rows)
        details = {'page_plans': len(plans), 'csv_rows': len(rows),
                   'plans_with_primary': sum(1 for plan in plans.values() if text_of(as_dict(plan).get('primary')))}
        return self.verdict(
            tally, details=details,
            passed_summary=('the keyword reports keep their contract: ' + counted(len(plans), 'page plan') + ', '
                            + counted(len(rows), 'keyword row')),
            failed_summary=(counted(tally.failed, 'keyword report check') + ' failed over ' + counted(len(plans), 'page plan')
                            + ' and ' + counted(len(rows), 'keyword row')))

    # ------------------------------------------------------------------ keyword_map.json
    @staticmethod
    def check_keyword_map(run, tally):
        """The map parses, carries its schema version and holds page plans. Returns {page id: plan} (any type)."""
        keyword_map, problem = read_json_object(run, KEYWORD_MAP)
        if not tally.check(problem is None, KEYWORD_MAP + ' is not usable: ' + str(problem), evidence=KEYWORD_MAP,
                           severity=SEVERITY_CRITICAL, suggestion=RERUN_SUGGESTION):
            return {}
        tally.check(keyword_map.get('schema') == KEYWORD_RESEARCH_SCHEMA_VERSION,
                    KEYWORD_MAP + ' has schema ' + short_text(keyword_map.get('schema'), 60) + ', expected '
                    + KEYWORD_RESEARCH_SCHEMA_VERSION, evidence=KEYWORD_MAP)
        plans = as_dict(keyword_map.get('pages'))
        tally.check(bool(plans), KEYWORD_MAP + ' holds no page plans', evidence=KEYWORD_MAP, severity=SEVERITY_CRITICAL,
                    suggestion=NO_PLANS_SUGGESTION)
        if plans:
            with_primary = [page_id for page_id, plan in plans.items() if text_of(as_dict(plan).get('primary'))]
            tally.check(bool(with_primary), 'no page has a primary keyword: the on-page stage gets nothing researched',
                        evidence={'pages': len(plans)}, severity=SEVERITY_CRITICAL, suggestion=NO_PLANS_SUGGESTION)
        return plans

    def check_plan(self, tally, page_id, plan):
        where = {'file': KEYWORD_MAP, 'page': page_id}
        if not tally.check(isinstance(plan, dict), 'the plan of page ' + page_id + ' is not an object', evidence=where):
            return
        tally.check(plan.get('page_id') == page_id, 'plan ' + page_id + ' names another page_id: '
                    + short_text(plan.get('page_id'), 60), evidence=where)
        tally.check(bool(text_of(plan.get('url'))), 'plan ' + page_id + ' has no URL', evidence=where)
        tally.check(plan.get('status') in KEYWORD_PLAN_STATUSES, 'plan ' + page_id + ' has status '
                    + short_text(plan.get('status'), 40) + ', allowed: ' + ', '.join(KEYWORD_PLAN_STATUSES), evidence=where)
        tally.check(plan.get('intent') is None or plan.get('intent') in KEYWORD_INTENTS,
                    'plan ' + page_id + ' has intent ' + short_text(plan.get('intent'), 40) + ', allowed: '
                    + ', '.join(KEYWORD_INTENTS), evidence=where)
        primary = plan.get('primary')
        tally.check(primary is None or bool(text_of(primary)), 'plan ' + page_id + ' has an empty primary keyword',
                    evidence=where)
        tally.check(bool(text_of(primary)) or plan.get('status') != COMPLETE_STATUS,
                    'plan ' + page_id + ' is `complete` but has no primary keyword', evidence=where,
                    suggestion='A page without a primary keyword must say why (status partial / failed).')
        self.check_plan_keywords(tally, page_id, plan, where)

    @staticmethod
    def check_plan_keywords(tally, page_id, plan, where):
        """The slots are lists of non-empty strings and no keyword is on the page twice."""
        keywords = [plan.get('primary')] if text_of(plan.get('primary')) else []
        for slot in KEYWORD_PLAN_SLOTS:
            values = plan.get(slot)
            well_formed = isinstance(values, list) and all(text_of(value) for value in values)
            tally.check(well_formed, 'plan ' + page_id + ' slot `' + slot + '` is not a list of non-empty keywords',
                        evidence={**where, 'slot': slot, 'value': short_text(values, 120)})
            keywords += [value for value in as_list(values) if text_of(value)]
        repeated = [keyword for keyword, count in Counter(normalised_keyword(k) for k in keywords).items() if count > 1]
        tally.check(not repeated, 'plan ' + page_id + ' lists a keyword more than once: ' + ', '.join(repeated[:5]),
                    evidence={**where, 'repeated': repeated[:5]})

    # ------------------------------------------------------------------ keywords/pages/<id>.json
    @staticmethod
    def check_page_audits(run, tally, plans):
        """One item per researched page: it has a plan in the map, or its loop recorded why there is none."""
        for relative_path in run.report_files(KEYWORD_PAGE_AUDITS_GLOB):
            audit, problem = read_json_object(run, relative_path)
            if not tally.check(problem is None, relative_path + ' is not usable: ' + str(problem), evidence=relative_path,
                               suggestion=RERUN_SUGGESTION):
                continue
            page_id = text_of(as_dict(audit.get('page')).get('page_id')) or relative_path.rsplit('/', 1)[-1][:-len('.json')]
            reason = as_dict(audit.get('loop')).get('error')
            tally.check(page_id in plans or bool(reason),
                        'page ' + page_id + ' was researched but has no plan in ' + KEYWORD_MAP + ' and no recorded reason',
                        evidence=relative_path)

    # ------------------------------------------------------------------ keyword_research.csv
    def check_csv(self, run, tally):
        """Every row keeps the contract. Returns the rows ([] when the CSV is missing or unreadable)."""
        rows, columns, problem = read_csv_rows(run, KEYWORD_CSV)
        if not tally.check(problem is None, KEYWORD_CSV + ' is not usable: ' + str(problem), evidence=KEYWORD_CSV,
                           suggestion=RERUN_SUGGESTION):
            return []
        missing = [column for column in REQUIRED_CSV_COLUMNS if column not in columns]
        if not tally.check(not missing, KEYWORD_CSV + ' lacks the columns ' + ', '.join(missing), evidence=KEYWORD_CSV):
            return rows
        seen = Counter((text_of(row.get('page_id')), normalised_keyword(row.get('keyword'))) for row in rows)
        for line, row in enumerate(rows, start=2):   # line 1 is the header
            self.check_csv_row(tally, row, line, columns, seen)
        return rows

    @staticmethod
    def check_csv_row(tally, row, line, columns, seen):
        """One item per row: every part of the row holds (the finding lists all problems of the row)."""
        keyword = normalised_keyword(row.get('keyword'))
        problems = []
        if not keyword:
            problems.append('empty keyword')
        elif seen[(text_of(row.get('page_id')), keyword)] > 1:
            problems.append('keyword listed more than once for this page')
        if row.get('final_status') not in KEYWORD_FINAL_STATUSES:
            problems.append('final_status ' + short_text(row.get('final_status'), 40) + ' is not allowed')
        if text_of(row.get('decision')) and row.get('decision') not in KEYWORD_DECISIONS:
            problems.append('decision ' + short_text(row.get('decision'), 40) + ' is not allowed')
        for column in columns:
            low, high = KEYWORD_METRIC_RANGES.get(column) or (
                KEYWORD_FACTOR_RANGE if column.startswith(KEYWORD_FACTOR_COLUMN_PREFIX) else (None, None))
            cell = text_of(row.get(column))
            if (low, high) == (None, None) or not cell:
                continue
            if number_or_none(cell) is None:
                problems.append(column + ' is not a number: ' + short_text(cell, 30))
            elif number_out_of_range(cell, low, high):
                problems.append(column + ' = ' + cell + ' is outside ' + range_text(low, high))
        tally.check(not problems, KEYWORD_CSV + ' line ' + str(line) + ': ' + '; '.join(problems),
                    evidence={'file': KEYWORD_CSV, 'line': line, 'page': row.get('page_id'), 'keyword': row.get('keyword')},
                    suggestion='A keyword row outside its contract means a provider value or a judge verdict was written '
                               'without validation; find where that column is filled in keyword_research/.')

    # ------------------------------------------------------------------ the files agree with each other
    @staticmethod
    def check_files_agree(run, tally, plans, rows):
        if not rows:
            return
        summary, problem = read_json_object(run, KEYWORD_SUMMARY)
        if tally.check(problem is None, KEYWORD_SUMMARY + ' is not usable: ' + str(problem), evidence=KEYWORD_SUMMARY):
            tally.check(summary.get('candidates') == len(rows),
                        KEYWORD_SUMMARY + ' counts ' + short_text(summary.get('candidates'), 20) + ' candidates, the CSV has '
                        + str(len(rows)) + ' rows', evidence={'summary': summary.get('candidates'), 'csv_rows': len(rows)})
            tally.check(summary.get('pages') == len(plans),
                        KEYWORD_SUMMARY + ' counts ' + short_text(summary.get('pages'), 20) + ' pages, ' + KEYWORD_MAP
                        + ' has ' + str(len(plans)), evidence={'summary': summary.get('pages'), 'plans': len(plans)})
        primaries = {(text_of(row.get('page_id')), normalised_keyword(row.get('keyword'))) for row in rows
                     if row.get('final_status') == PRIMARY_STATUS}
        for page_id, plan in plans.items():
            primary = normalised_keyword(as_dict(plan).get('primary'))
            if primary:
                tally.check((page_id, primary) in primaries,
                            'the primary keyword of page ' + page_id + ' is not a `primary` row of the CSV: ' + primary,
                            evidence={'page': page_id, 'primary': primary},
                            suggestion='keyword_map.json and keyword_research.csv are written from the same mapping; a '
                                       'difference means one of them was not rewritten by this run.')
