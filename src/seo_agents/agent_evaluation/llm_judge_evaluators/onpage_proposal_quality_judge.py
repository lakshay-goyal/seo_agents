"""OnpageProposalQualityJudge: are the on-page change proposals useful and truthful?

Code already checks what has a rule (title and meta description length, one H1, valid JSON-LD). This judge grades
what has none: is a proposal SPECIFIC enough to apply, does its new text say only what the page's facts support, is
it sound SEO practice for this page's query, would the site owner be glad to merge it?

Reads (under seo_reports/onpage/, written by seo_optimization/optimization_report_output/onpage_report_writer.py):
    pages/<id>.json     `changes` (the default review list; `changes_more` when it is empty), `intent`
                        {page_type, primary_query, intent, brand_name}, `quality` {verdict, reasons}, `url`

Evidence (rubric 'onpage-proposal-quality'):
    pages_with_proposals / proposals_total       over the pages that were looked at
    samples    [{'page': {url, page_type, primary_query, search_intent, brand_name, quality_verdict, quality_reasons},
                 'proposal': {id, check, field, op, status, blocked_by, impact, effort, confidence,
                              current, value, rationale, serves, depends_on, target: {file, scope, verified},
                              supporting_facts, fact_check}}]

Sampling: pages evenly spread over the report folder, then proposals evenly spread over those pages.

Skipped when there are no on-page page reports, or when they hold no change proposal.
"""

from seo_agents.agent_evaluation.evaluation_domain_models import EvaluationCategory
from seo_agents.agent_evaluation.llm_judge_evaluators.base_llm_judge_evaluator import BaseLlmJudgeEvaluator
from seo_agents.agent_evaluation.llm_judge_evaluators.evidence_sampling import (as_dict, as_json_text, as_list,
                                                                                compact_fields, evenly_spread_sample,
                                                                                shorten_text, text_list)

PAGE_FILES_PATTERN = 'onpage/pages/*.json'
PAGES_READ = 12                  # page reports opened to find proposals (evenly spread over the folder)
SHORT_FIELD_CHARS = 240
PROPOSAL_PLAIN_FIELDS = ('id', 'check', 'field', 'op', 'status', 'blocked_by', 'impact', 'effort', 'confidence')
TARGET_FIELDS = ('file', 'scope', 'verified', 'placement')


class OnpageProposalQualityJudge(BaseLlmJudgeEvaluator):
    name = 'onpage_proposal_quality_judge'
    rubric_name = 'onpage-proposal-quality'
    category = EvaluationCategory.OUTPUT_QUALITY
    stage = 'onpage'
    description = 'Are the on-page change proposals specific, actionable, true to the page facts and sound SEO practice?'

    def evidence_missing_reason(self, run):
        if not run.report_files(PAGE_FILES_PATTERN):
            return 'no on-page page reports (seo_reports/' + PAGE_FILES_PATTERN + ')'
        if not self.pages_with_proposals(run):
            return 'the on-page page reports hold no change proposal'
        return None

    def collect_evidence(self, run):
        pages = self.pages_with_proposals(run)
        if not pages:
            return None
        candidates = [(page, proposal) for page, proposals in pages for proposal in proposals]
        sampled = evenly_spread_sample(candidates, self.sample_size())
        return {'pages_with_proposals': len(pages), 'proposals_total': len(candidates),
                'samples': [{'page': self.page_facts(page), 'proposal': self.proposal_facts(proposal)}
                            for page, proposal in sampled]}

    # ------------------------------------------------------------------ reading the page reports
    def pages_with_proposals(self, run):
        """[(page report dict, its proposals)] for an even spread of the page reports that hold proposals."""
        pages = []
        for relative_path in evenly_spread_sample(run.report_files(PAGE_FILES_PATTERN), PAGES_READ):
            page = as_dict(run.read_report_json(relative_path))
            proposals = [change for change in as_list(page.get('changes')) or as_list(page.get('changes_more'))
                         if isinstance(change, dict)]
            if proposals:
                pages.append((page, proposals))
        return pages

    # ------------------------------------------------------------------ one sample
    @staticmethod
    def page_facts(page):
        intent, quality = as_dict(page.get('intent')), as_dict(page.get('quality'))
        return {'url': page.get('url'), 'page_type': intent.get('page_type'),
                'primary_query': intent.get('primary_query'), 'search_intent': intent.get('intent'),
                'brand_name': intent.get('brand_name'), 'quality_verdict': quality.get('verdict'),
                'quality_reasons': text_list(quality.get('reasons'), 3)}

    def proposal_facts(self, proposal):
        """The fields a reviewer reads: what changes, where, from what to what, why, and on which facts.
        `current` and `value` are text for a text edit and JSON for a structured one (set_json): both become text."""
        text_chars = self.chars_per_sample() // 3
        evidence = as_dict(proposal.get('evidence'))
        facts = {key: proposal.get(key) for key in PROPOSAL_PLAIN_FIELDS if proposal.get(key) is not None}
        facts.update({'current': shorten_text(as_json_text(proposal.get('current')), text_chars),
                      'value': shorten_text(as_json_text(proposal.get('value')), text_chars),
                      'rationale': shorten_text(proposal.get('rationale'), SHORT_FIELD_CHARS * 2),
                      'serves': text_list(proposal.get('serves'), 6, 120),
                      'depends_on': text_list(proposal.get('depends_on'), 4, 80),
                      'target': {key: as_dict(proposal.get('target')).get(key) for key in TARGET_FIELDS
                                 if as_dict(proposal.get('target')).get(key) is not None},
                      'supporting_facts': [shorten_text(as_json_text(fact), SHORT_FIELD_CHARS)
                                           for fact in as_list(evidence.get('facts'))[:6]],
                      'fact_check': compact_fields(evidence.get('fact_check'), SHORT_FIELD_CHARS, 5)})
        return facts
