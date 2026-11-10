"""ReportUsefulnessJudge: would the reports, taken together, help the site owner improve their SEO?

Every other judge looks at one stage. This one reads what the owner reads in the pull request - a slice of ALL the
reports side by side - and asks the owner's questions: is it clear what to do first, are the recommendations
concrete, and do the stages agree with each other (does the on-page plan target the keyword the keyword stage
chose for that page)? A contradiction between two stages is invisible to an evaluator that reads only one.

Reads (under seo_reports/):
    keywords/keyword_map.json       `pages` {page_id: plan}
    keywords/summary.json           counts, `degraded`, `warnings`
    onpage/pages/<page_id>.json     `url`, `intent`, `quality`, `changes`, `changes_more`, `advice`, `client_inputs`
    onpage/site.json                `changes` (site-wide), `apply_order`
    offpage/summary.json            counts, `top_opportunities`, `warnings`, `errors`, `approval_required`

Evidence (rubric 'report-usefulness'):
    reports_present     {'keywords', 'onpage', 'offpage'}: which stages wrote something
    pipeline_errors     the errors the pipeline recorded
    keyword_research    the keyword summary, short (None when the stage wrote nothing)
    onpage_site_wide    the first site-wide changes and the apply order (None when missing)
    offpage             the off-page summary, short, with its top opportunities (None when missing)
    samples             [{'page_id', 'url', 'keyword_plan': {...} | None, 'onpage': {...} | None}]: the SAME page
                        as the keyword stage and the on-page stage see it

Skipped when none of the three stages wrote a report.
"""

from pathlib import PurePosixPath

from seo_agents.agent_evaluation.evaluation_domain_models import EvaluationCategory
from seo_agents.agent_evaluation.llm_judge_evaluators.base_llm_judge_evaluator import BaseLlmJudgeEvaluator
from seo_agents.agent_evaluation.llm_judge_evaluators.evidence_sampling import (as_dict, as_json_text, as_list,
                                                                                compact_fields, evenly_spread_sample,
                                                                                is_safe_file_stem, shorten_text,
                                                                                text_list)

KEYWORD_MAP_FILE = 'keywords/keyword_map.json'
KEYWORD_SUMMARY_FILE = 'keywords/summary.json'
ONPAGE_PAGE_FILES_PATTERN = 'onpage/pages/*.json'
ONPAGE_PAGE_FILE = 'onpage/pages/{}.json'
ONPAGE_SITE_FILE = 'onpage/site.json'
OFFPAGE_SUMMARY_FILE = 'offpage/summary.json'
KEYWORD_SUMMARY_FIELDS = ('pages', 'pages_complete', 'pages_partial', 'pages_failed', 'candidates', 'final_status',
                          'cannibalization', 'degraded', 'providers_available', 'warnings', 'generator_failures')
OFFPAGE_SUMMARY_FIELDS = ('opportunities', 'by_type', 'by_action', 'by_risk', 'drafts_prepared', 'draft_failures',
                          'unavailable_sources', 'warnings', 'errors', 'approval_required')
OPPORTUNITY_ROW_FIELDS = ('type', 'action', 'priority', 'score', 'risk', 'prospect', 'target_page', 'why', 'next_step')
CHANGE_FIELDS = ('field', 'op', 'status', 'impact', 'effort')
CHANGES_PER_PAGE = 3
SITE_WIDE_CHANGES = 5
TOP_OPPORTUNITIES = 5
SHORT_FIELD_CHARS = 240
PIPELINE_ERRORS_SHOWN = 8


class ReportUsefulnessJudge(BaseLlmJudgeEvaluator):
    name = 'report_usefulness_judge'
    rubric_name = 'report-usefulness'
    category = EvaluationCategory.OUTPUT_QUALITY
    stage = 'pipeline'
    description = 'Would the reports help the site owner improve SEO: clear, prioritised and consistent across stages?'

    def evidence_missing_reason(self, run):
        if not any(self.reports_present(run).values()):
            return 'no keyword, on-page or off-page report to read under seo_reports/'
        return None

    def collect_evidence(self, run):
        present = self.reports_present(run)
        if not any(present.values()):
            return None
        keyword_plans = as_dict(as_dict(run.read_report_json(KEYWORD_MAP_FILE)).get('pages'))
        page_ids = self.sampled_page_ids(run, keyword_plans)
        errors = run.pipeline_errors[:PIPELINE_ERRORS_SHOWN]
        return {'reports_present': present,
                'pipeline_errors': [shorten_text(error, SHORT_FIELD_CHARS) for error in errors],
                'keyword_research': self.keyword_research_summary(run),
                'onpage_site_wide': self.onpage_site_wide(run),
                'offpage': self.offpage_summary(run),
                'samples': [self.page_sample(run, page_id, keyword_plans) for page_id in page_ids]}

    # ------------------------------------------------------------------ which reports, which pages
    @staticmethod
    def reports_present(run):
        return {'keywords': run.report_exists(KEYWORD_MAP_FILE),
                'onpage': bool(run.report_files(ONPAGE_PAGE_FILES_PATTERN)),
                'offpage': run.report_exists(OFFPAGE_SUMMARY_FILE)}

    def sampled_page_ids(self, run, keyword_plans):
        """An even spread over every page id that the keyword stage or the on-page stage reported on."""
        onpage_ids = {PurePosixPath(path.replace('\\', '/')).stem for path in run.report_files(ONPAGE_PAGE_FILES_PATTERN)}
        return evenly_spread_sample(sorted(onpage_ids | set(keyword_plans)), self.sample_size())

    # ------------------------------------------------------------------ the three stage summaries
    @staticmethod
    def keyword_research_summary(run):
        summary = as_dict(run.read_report_json(KEYWORD_SUMMARY_FILE))
        return compact_fields({key: summary.get(key) for key in KEYWORD_SUMMARY_FIELDS}, SHORT_FIELD_CHARS, 5) or None

    def onpage_site_wide(self, run):
        site = as_dict(run.read_report_json(ONPAGE_SITE_FILE))
        if not site:
            return None
        changes = [change for change in as_list(site.get('changes')) if isinstance(change, dict)]
        return {'changes_total': len(changes),
                'changes': [self.change_headline(change) for change in changes[:SITE_WIDE_CHANGES]],
                'apply_order': text_list(site.get('apply_order'), 8, 160)}

    @staticmethod
    def offpage_summary(run):
        summary = as_dict(run.read_report_json(OFFPAGE_SUMMARY_FILE))
        if not summary:
            return None
        short = compact_fields({key: summary.get(key) for key in OFFPAGE_SUMMARY_FIELDS}, SHORT_FIELD_CHARS, 5)
        top_rows = [row for row in as_list(summary.get('top_opportunities')) if isinstance(row, dict)]
        short['top_opportunities'] = [compact_fields({key: row.get(key) for key in OPPORTUNITY_ROW_FIELDS}, SHORT_FIELD_CHARS)
                                      for row in top_rows[:TOP_OPPORTUNITIES]]
        return short

    # ------------------------------------------------------------------ one page, as two stages see it
    def page_sample(self, run, page_id, keyword_plans):
        plan = as_dict(keyword_plans.get(page_id))
        page = as_dict(run.read_report_json(ONPAGE_PAGE_FILE.format(page_id))) if is_safe_file_stem(page_id) else {}
        return {'page_id': page_id, 'url': page.get('url') or plan.get('url'),
                'keyword_plan': self.keyword_plan_headline(plan) if plan else None,
                'onpage': self.onpage_headline(page) if page else None}

    @staticmethod
    def keyword_plan_headline(plan):
        return {'primary': plan.get('primary'), 'intent': plan.get('intent'), 'status': plan.get('status'),
                'secondary': text_list(plan.get('secondary'), 4, 80), 'questions': text_list(plan.get('questions'), 3, 120)}

    def onpage_headline(self, page):
        intent, quality = as_dict(page.get('intent')), as_dict(page.get('quality'))
        changes = [change for change in as_list(page.get('changes')) if isinstance(change, dict)]
        counts = {key: len(as_list(page.get(key))) for key in ('changes', 'changes_more', 'advice', 'client_inputs')}
        return {'primary_query': intent.get('primary_query'), 'query_source': intent.get('query_source'),
                'quality_verdict': quality.get('verdict'), 'quality_reasons': text_list(quality.get('reasons'), 3),
                'counts': counts,
                'first_changes': [self.change_headline(change) for change in changes[:CHANGES_PER_PAGE]]}

    @staticmethod
    def change_headline(change):
        """One change as the owner skims it: what, how important, the new value and the reason."""
        headline = {key: change.get(key) for key in CHANGE_FIELDS if change.get(key) is not None}
        headline['value'] = shorten_text(as_json_text(change.get('value')), SHORT_FIELD_CHARS)
        headline['rationale'] = shorten_text(change.get('rationale'), SHORT_FIELD_CHARS)
        return headline
