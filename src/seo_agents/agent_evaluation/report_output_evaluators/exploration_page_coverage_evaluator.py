"""ExplorationPageCoverageEvaluator: is each discovered page described well enough for the later stages?

The page records in site_model/pages/ are what keyword research and the on-page checks read. Per page this evaluator
checks the fields those stages use, and per site the things that quietly make the later work worse:

    page fields       a URL, a `head` with a `title` field (the title, or its absence, is recorded as {'value': ...})
    duplicate URLs    two page rows with the same URL (the same page would be researched and optimised twice)
    workable pages    at least one real page: not only route templates or pages that answer 4xx / 5xx
                      (the same rule as exploration_report_reader/page_selection.py `selectable`)
    attribution       the site model promises {value, method, edit, confidence} for every value; a value without an
                      edit location can only become a `needs_input` proposal, so the share of such values is bounded
    collectors        repo_context.json holds a result for each of the 17 SEO signal collectors, none with an error

Skipped when the index lists no pages: exploration_reports_present reports that.
"""

from collections import Counter

from seo_agents.agent_evaluation.report_output_evaluators.base_report_output_evaluator import ReportOutputEvaluator
from seo_agents.agent_evaluation.report_output_evaluators.report_content_readers import exploration_page_urls
from seo_agents.agent_evaluation.report_output_evaluators.report_evaluator_helpers import (CheckTally, as_dict, as_list,
                                                                                           counted, read_json_object,
                                                                                           short_text, text_of)
from seo_agents.agent_evaluation.report_output_evaluators.report_file_locations import (ATTRIBUTED_HEAD_FIELDS,
                                                                                        REPO_CONTEXT,
                                                                                        SEO_SIGNAL_COLLECTOR_NAMES,
                                                                                        SITE_MODEL_FOLDER, STEP_EXPLORE)

# More than half of the head values without an edit location: the on-page stage can describe changes but cannot say
# where to make them. A judgement call, not a value taken from the stages.
MAX_UNATTRIBUTED_VALUE_SHARE = 0.5
FIRST_HTTP_ERROR_STATUS = 400
ERROR_MARKER_KEYS = ('error', 'errors', 'exception')


class ExplorationPageCoverageEvaluator(ReportOutputEvaluator):
    name = 'exploration_page_coverage'
    stage = STEP_EXPLORE
    pipeline_step = STEP_EXPLORE
    output_folder = SITE_MODEL_FOLDER
    how_to_fix = ('Open site_model/pages/<id>.json of the pages named in the findings and compare them with a page that '
                  'passes; the page records are assembled in codebase_exploration/site_model/site_model_assembly/.')
    description = ('Every discovered page has the fields later stages use (URL, recorded title), URLs are unique, at '
                   'least one page is workable, most values have an edit location, and all 17 collectors reported.')

    def not_applicable_reason(self, run):
        reason = super().not_applicable_reason(run)
        if reason:
            return reason
        urls, problem = exploration_page_urls(run)
        if problem or not urls:
            return 'the site model lists no pages to check (exploration_reports_present reports it)'
        return None

    def evaluate(self, run):
        tally = CheckTally()
        urls = exploration_page_urls(run)[0]
        records = self.page_records(run, urls)
        for page_id, record in records.items():
            self.check_page_fields(tally, page_id, record)
        self.check_duplicate_urls(tally, urls)
        workable = [page_id for page_id, record in records.items() if self.is_workable(record)]
        tally.check(bool(workable), 'no page is workable: every page is a route template, not a page, or answers 4xx / 5xx',
                    evidence={'pages': len(records)},
                    suggestion='Pass --site-url or --build so route templates are expanded into real URLs.')
        unattributed_share = self.check_attribution(tally, records)
        collectors_missing = self.check_collectors(run, tally)
        details = {'pages': len(urls), 'page_records_read': len(records), 'workable_pages': len(workable),
                   'unattributed_value_share': unattributed_share, 'collectors_missing': collectors_missing}
        return self.verdict(
            tally, details=details,
            passed_summary=(counted(len(records), 'page') + ' described for the later stages; ' + str(len(workable))
                            + ' workable, all ' + str(len(SEO_SIGNAL_COLLECTOR_NAMES)) + ' collectors reported'),
            failed_summary=counted(tally.failed, 'page coverage check') + ' failed over ' + counted(len(records), 'page'))

    @staticmethod
    def page_records(run, urls):
        """{page id: page record} for the page files that are readable (the others are reported by
        exploration_reports_present)."""
        records = {}
        for page_id in urls:
            record, problem = read_json_object(run, SITE_MODEL_FOLDER + '/pages/' + page_id + '.json')
            if not problem:
                records[page_id] = record
        return records

    @staticmethod
    def check_page_fields(tally, page_id, record):
        tally.check(bool(text_of(record.get('url'))), 'page ' + page_id + ' has no URL', evidence=page_id)
        title = as_dict(record.get('head')).get('title')
        tally.check(isinstance(title, dict) and 'value' in title,
                    'page ' + page_id + ' does not record its title (not even as absent)',
                    evidence={'page': page_id, 'head.title': short_text(title, 120)},
                    suggestion='A page without a recorded title field cannot get a title proposal; check why the head of '
                               'this page was not read.')

    @staticmethod
    def check_duplicate_urls(tally, urls):
        """One item per distinct URL: exactly one page row has it."""
        counts = Counter(url for url in urls.values() if url)
        for url, count in counts.items():
            tally.check(count == 1, 'URL ' + url + ' is listed ' + str(count) + ' times in the site model',
                        evidence={'url': url, 'page_ids': [page_id for page_id, page_url in urls.items() if page_url == url]},
                        suggestion='Deduplicate the URL manifest: the same page is researched and optimised once per row.')

    @staticmethod
    def is_workable(record):
        """Same rule as exploration_report_reader/page_selection.py `selectable`."""
        status = as_dict(record.get('http')).get('http_status')
        is_error = isinstance(status, int) and status >= FIRST_HTTP_ERROR_STATUS
        return record.get('instance_status') != 'template' and record.get('kind', 'page') == 'page' and not is_error

    @staticmethod
    def check_attribution(tally, records):
        """One item: the share of head values without an edit location stays under the limit. Returns the share."""
        valued, unattributed = 0, []
        for page_id, record in records.items():
            head = as_dict(record.get('head'))
            for name in ATTRIBUTED_HEAD_FIELDS:
                field = as_dict(head.get(name))
                if field.get('value') in (None, ''):
                    continue
                valued += 1
                if not text_of(as_dict(field.get('edit')).get('file')):
                    unattributed.append(page_id + ':head.' + name)
        share = round(len(unattributed) / valued, 3) if valued else 0.0
        tally.check(share <= MAX_UNATTRIBUTED_VALUE_SHARE,
                    str(len(unattributed)) + ' of ' + str(valued) + ' head values have no edit location in the source',
                    evidence={'share': share, 'limit': MAX_UNATTRIBUTED_VALUE_SHARE, 'first': unattributed[:8]},
                    suggestion='Values without an edit location become needs_input proposals. Check the gap workers in '
                               'site_model/site.json (`gap_workers`) and whether the framework adapter matched the routes.')
        return share

    @staticmethod
    def check_collectors(run, tally):
        """One item per collector: it reported, and its result carries no error marker. Returns the missing names."""
        context, problem = read_json_object(run, REPO_CONTEXT)
        if problem:
            tally.note(REPO_CONTEXT + ' is not usable, so the collector results cannot be checked '
                       '(exploration_reports_present reports the file)', evidence=REPO_CONTEXT)
            return list(SEO_SIGNAL_COLLECTOR_NAMES)
        results = as_dict(context.get('agents'))     # JSON key 'agents' = the collector results (report contract)
        reported = set(results) | {name for name in as_list(as_dict(context.get('summary')).get('agents_run'))
                                   if isinstance(name, str)}
        missing = [name for name in SEO_SIGNAL_COLLECTOR_NAMES if name not in reported]
        for name in SEO_SIGNAL_COLLECTOR_NAMES:
            result = as_dict(results.get(name))
            marker = next((key for key in ERROR_MARKER_KEYS if result.get(key)), None)
            tally.check(name in reported and marker is None,
                        'collector ' + name + (' reported an error' if marker else ' has no result in ' + REPO_CONTEXT),
                        evidence={'collector': name, 'error': short_text(result.get(marker), 200) if marker else None},
                        suggestion='Every SEO signal collector must report; a missing one leaves a whole category of '
                                   'evidence (e.g. structured data, hreflang) out of the reports.')
        return missing
