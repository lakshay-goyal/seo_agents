"""KeywordRelevanceJudge: are the keywords the agent chose for a page really about that page?

The keyword stage already scores every candidate (volume, difficulty, the Jev judge). This is the independent
second look at its RESULT, the plan the on-page stage builds on: would a person searching the primary keyword be
satisfied by this page, do the secondary keywords and questions belong to the same topic and search intent, do two
pages compete for the same keyword (cannibalization), is anything off-topic or unsafe for the brand?

Reads (all under seo_reports/keywords/, written by keyword_research/keyword_report_output/keyword_report_writer.py):
    keyword_map.json         `pages` {page_id: plan}, `business`, `market`
    pages/<page_id>.json     `page` {title, description, page_type, headings, copy}: what the page is about
                             (optional: without it the judge only has the URL)

Evidence (rubric 'keyword-relevance'):
    business, market                 what the site is and where it sells
    primary_keyword_by_url           the primary keyword of EVERY page (to spot two pages targeting the same one)
    pages_with_keywords / pages_total
    samples    [{'page_id', 'url', 'page': {title, description, page_type, headings, copy_excerpt},
                 'keyword_plan': {intent, journey_stage, primary, secondary, questions, conversational,
                                  short_tail, cluster_role, status}}]

Skipped when keyword_map.json is missing or unreadable, or when no page has a keyword.
"""

from seo_agents.agent_evaluation.evaluation_domain_models import EvaluationCategory
from seo_agents.agent_evaluation.llm_judge_evaluators.base_llm_judge_evaluator import BaseLlmJudgeEvaluator
from seo_agents.agent_evaluation.llm_judge_evaluators.evidence_sampling import (as_dict, compact_fields,
                                                                                evenly_spread_sample, is_safe_file_stem,
                                                                                shorten_text, text_list)

KEYWORD_MAP_FILE = 'keywords/keyword_map.json'
PAGE_FILE = 'keywords/pages/{}.json'
BUSINESS_FIELD_CHARS = 300
PRIMARY_KEYWORD_ROWS = 80        # pages listed in primary_keyword_by_url
KEYWORD_LIST_KEYS = ('primary', 'secondary', 'questions', 'conversational', 'short_tail')


class KeywordRelevanceJudge(BaseLlmJudgeEvaluator):
    name = 'keyword_relevance_judge'
    rubric_name = 'keyword-relevance'
    category = EvaluationCategory.OUTPUT_QUALITY
    stage = 'keywords'
    description = 'Are the accepted keywords relevant to their page and its search intent, without cannibalization?'

    def evidence_missing_reason(self, run):
        keyword_map = run.read_report_json(KEYWORD_MAP_FILE)
        if keyword_map is None:
            return self.report_unavailable_reason(run, KEYWORD_MAP_FILE)
        if not self.plans_with_keywords(keyword_map):
            return 'seo_reports/' + KEYWORD_MAP_FILE + ' has no page with a keyword'
        return None

    def collect_evidence(self, run):
        keyword_map = run.read_report_json(KEYWORD_MAP_FILE)
        plans = self.plans_with_keywords(keyword_map)
        if not plans:
            return None
        sampled = evenly_spread_sample(sorted(plans.items()), self.sample_size())
        return {'business': compact_fields(keyword_map.get('business'), BUSINESS_FIELD_CHARS),
                'market': keyword_map.get('market'),
                'pages_total': len(as_dict(keyword_map.get('pages'))),
                'pages_with_keywords': len(plans),
                'primary_keyword_by_url': self.primary_keyword_by_url(plans),
                'samples': [self.sample_of(run, page_id, plan) for page_id, plan in sampled]}

    # ------------------------------------------------------------------ reading keyword_map.json
    @staticmethod
    def plans_with_keywords(keyword_map):
        """{page_id: plan} for the pages that have at least one keyword of any kind ({} for an odd file)."""
        pages = as_dict(as_dict(keyword_map).get('pages'))
        return {page_id: plan for page_id, plan in pages.items()
                if isinstance(plan, dict) and any(plan.get(key) for key in KEYWORD_LIST_KEYS)}

    @staticmethod
    def primary_keyword_by_url(plans):
        rows = sorted((str(plan.get('url') or page_id), plan.get('primary')) for page_id, plan in plans.items())
        return dict(rows[:PRIMARY_KEYWORD_ROWS])

    # ------------------------------------------------------------------ one sample
    def sample_of(self, run, page_id, plan):
        return {'page_id': page_id, 'url': plan.get('url'), 'page': self.page_facts(run, page_id),
                'keyword_plan': {'intent': plan.get('intent'), 'journey_stage': plan.get('journey_stage'),
                                 'primary': plan.get('primary'),
                                 'secondary': text_list(plan.get('secondary'), 10),
                                 'questions': text_list(plan.get('questions'), 6),
                                 'conversational': text_list(plan.get('conversational'), 4),
                                 'short_tail': text_list(plan.get('short_tail'), 6),
                                 'cluster_role': as_dict(plan.get('cluster')).get('role'),
                                 'status': plan.get('status')}}

    def page_facts(self, run, page_id):
        """What the page is about, from the keyword stage's per-page audit file (None when it is not there)."""
        if not is_safe_file_stem(page_id):
            return None
        page = as_dict(as_dict(run.read_report_json(PAGE_FILE.format(page_id))).get('page'))
        if not page:
            return None
        copy_chars = self.chars_per_sample() // 2
        return {'title': shorten_text(page.get('title'), 200), 'description': shorten_text(page.get('description'), 320),
                'page_type': page.get('page_type'), 'headings': text_list(page.get('headings'), 10, 120),
                'copy_excerpt': shorten_text(' '.join(text_list(page.get('copy'), 40, 2000)), copy_chars)}
