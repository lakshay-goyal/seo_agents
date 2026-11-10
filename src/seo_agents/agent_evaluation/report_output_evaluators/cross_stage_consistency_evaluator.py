"""CrossStageConsistencyEvaluator: do the reports of the stages describe the same site and the same pages?

Each stage reads what the previous one wrote. When a folder is left over from another run, or a stage silently fell
back to its own guesses, every file still looks fine on its own; only comparing them shows the break. Checked:

    keyword plans     every page in keywords/keyword_map.json exists in the exploration site model, with the same URL
    on-page pages     every page in onpage/index.json exists in the site model, with the same URL
    keyword placement for a page whose keyword plan has a primary keyword, the on-page keyword plan uses exactly that
                      keyword and says it came from keyword research (the on-page stage falls back to a model
                      hypothesis only for pages WITHOUT a researched primary)
    off-page matches  the client page an opportunity is matched to exists in the site model
    one site          the host named by exploration, the on-page reports and the off-page reports is the same

One item is counted per page / opportunity / host compared; the score is the share that agree.

Skipped when the site model cannot be read (exploration_reports_present reports it) or when no later stage wrote
reports to compare with it.
"""

from seo_agents.agent_evaluation.evaluation_domain_models import EvaluationCategory
from seo_agents.agent_evaluation.evaluation_framework.base_evaluator import BaseEvaluator
from seo_agents.agent_evaluation.report_output_evaluators.report_content_readers import (exploration_page_urls,
                                                                                         keyword_plans,
                                                                                         offpage_opportunities,
                                                                                         onpage_page_records, site_host)
from seo_agents.agent_evaluation.report_output_evaluators.report_evaluator_helpers import (NO_REPORTS_REASON, CheckTally,
                                                                                           as_dict, as_list, counted,
                                                                                           host_of, normalised_keyword,
                                                                                           read_json_object, text_of)
from seo_agents.agent_evaluation.report_output_evaluators.report_file_locations import (KEYWORD_MAP,
                                                                                        KEYWORD_SOURCE_RESEARCH,
                                                                                        OFFPAGE_OPPORTUNITIES,
                                                                                        OFFPAGE_SUMMARY, ONPAGE_INDEX,
                                                                                        SITE_MODEL_INDEX)

STALE_FOLDER_SUGGESTION = ('A page that one stage reports and exploration does not know means the folders come from '
                           'different runs or commits. Delete seo_reports/ and run the pipeline again, or re-run the '
                           'later stage on the current exploration output.')
KEYWORD_PLACEMENT_SUGGESTION = ('The on-page stage did not use the researched primary keyword of this page. Check that '
                                'keyword research ran BEFORE the on-page step and that keywords/keyword_map.json was '
                                'readable when the on-page `load` node ran (ExplorationReportsLoader.load_keyword_map).')


class CrossStageConsistencyEvaluator(BaseEvaluator):
    name = 'cross_stage_consistency'
    category = EvaluationCategory.OUTPUT_QUALITY
    stage = 'pipeline'
    description = ('Keyword plans, on-page proposals and off-page matches all refer to pages exploration found, the '
                   'on-page stage placed the researched primary keyword, and every report names the same site host.')

    def not_applicable_reason(self, run):
        if run.reports_dir is None or not run.reports_dir.is_dir():
            return NO_REPORTS_REASON
        if exploration_page_urls(run)[1]:
            return SITE_MODEL_INDEX + ' cannot be read (exploration_reports_present reports it)'
        later_reports = (KEYWORD_MAP, ONPAGE_INDEX, OFFPAGE_OPPORTUNITIES)
        if not any(run.report_exists(path) for path in later_reports):
            return 'only the exploration reports exist: there is nothing to compare them with'
        return None

    def evaluate(self, run):
        tally = CheckTally()
        known_pages = exploration_page_urls(run)[0]
        plans = keyword_plans(run)[0]
        for page_id, plan in plans.items():
            self.check_page_is_known(tally, known_pages, page_id, plan.get('url'), KEYWORD_MAP)
        onpage_rows = [row for row in as_list(as_dict(read_json_object(run, ONPAGE_INDEX)[0]).get('pages'))
                       if isinstance(row, dict)]
        for row in onpage_rows:
            self.check_page_is_known(tally, known_pages, text_of(row.get('id')), row.get('url'), ONPAGE_INDEX)
        self.check_keyword_placement(run, tally, plans)
        self.check_offpage_matches(run, tally, known_pages)
        hosts = self.check_one_site(run, tally)
        details = {'exploration_pages': len(known_pages), 'keyword_plans': len(plans), 'onpage_pages': len(onpage_rows),
                   'hosts': hosts}
        return self.result_for(tally, details)

    def result_for(self, tally, details):
        details = {**tally.counts(), **details}
        if tally.failed:
            return self.failed(counted(tally.failed, 'cross-stage comparison') + ' of ' + str(tally.checked) + ' disagree',
                               score=tally.score, findings=tally.findings, suggestions=tally.suggestions, details=details)
        return self.passed('the stages agree: ' + counted(tally.checked, 'comparison') + ' between exploration, keywords, '
                           'on-page and off-page hold', score=tally.score, details=details)

    @staticmethod
    def check_page_is_known(tally, known_pages, page_id, url, source_file):
        """One item per page a later stage reports: exploration knows the page id, with the same URL."""
        if not tally.check(page_id in known_pages, source_file + ' reports page ' + page_id + ' (' + text_of(url)
                           + '), which is not in the exploration site model',
                           evidence={'file': source_file, 'page': page_id, 'url': url}, suggestion=STALE_FOLDER_SUGGESTION):
            return
        tally.check(text_of(url) == known_pages[page_id], source_file + ' gives page ' + page_id + ' the URL ' + text_of(url)
                    + ', exploration says ' + known_pages[page_id],
                    evidence={'file': source_file, 'page': page_id, 'url': url, 'exploration_url': known_pages[page_id]},
                    suggestion=STALE_FOLDER_SUGGESTION)

    @staticmethod
    def check_keyword_placement(run, tally, plans):
        """One item per on-page page whose keyword plan has a researched primary keyword."""
        for relative_path, record in onpage_page_records(run):
            researched = normalised_keyword(as_dict(plans.get(text_of(record.get('id')))).get('primary'))
            if not researched:
                continue
            placed = as_dict(record.get('keyword_plan'))
            agrees = (normalised_keyword(placed.get('primary')) == researched
                      and placed.get('source') == KEYWORD_SOURCE_RESEARCH)
            tally.check(agrees, 'the on-page keyword plan of ' + text_of(record.get('url')) + ' uses "'
                        + normalised_keyword(placed.get('primary')) + '" (source ' + str(placed.get('source'))
                        + '), keyword research chose "' + researched + '"',
                        evidence={'file': relative_path, 'researched_primary': researched,
                                  'onpage_primary': placed.get('primary'), 'onpage_source': placed.get('source')},
                        suggestion=KEYWORD_PLACEMENT_SUGGESTION)

    @staticmethod
    def check_offpage_matches(run, tally, known_pages):
        """One item per opportunity that is matched to a client page: that page exists."""
        for opportunity in offpage_opportunities(run)[0]:
            page_id = text_of(as_dict(opportunity.get('match')).get('page_id'))
            if page_id:
                tally.check(page_id in known_pages, 'off-page opportunity ' + text_of(opportunity.get('id'))
                            + ' is matched to page ' + page_id + ', which is not in the exploration site model',
                            evidence={'file': OFFPAGE_OPPORTUNITIES, 'opportunity': opportunity.get('id'), 'page': page_id},
                            suggestion=STALE_FOLDER_SUGGESTION)

    @staticmethod
    def check_one_site(run, tally):
        """One item per report that names the site: it is the host exploration measured (else the first one named).
        Returns {report: host}."""
        onpage_index = as_dict(read_json_object(run, ONPAGE_INDEX)[0])
        offpage_summary = as_dict(read_json_object(run, OFFPAGE_SUMMARY)[0])
        onpage_origin = as_dict(onpage_index.get('source')).get('origin')
        offpage_domain = as_dict(offpage_summary.get('client')).get('domain')
        hosts = {'exploration (site_model/site.json)': site_host(run),
                 'on-page (' + ONPAGE_INDEX + ' source.origin)': host_of(onpage_origin),
                 'off-page (' + OFFPAGE_SUMMARY + ' client.domain)': host_of(offpage_domain)}
        hosts = {report: host for report, host in hosts.items() if host}
        reference = next(iter(hosts.values()), '')
        for report, host in list(hosts.items())[1:]:
            tally.check(host == reference, report + ' is about ' + host + ', the first report is about ' + reference,
                        evidence={'hosts': hosts},
                        suggestion='The stages worked on different sites: check --site-url and whether the report folders '
                                   'come from the same run.')
        return hosts
