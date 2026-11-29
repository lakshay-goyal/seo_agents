"""OffpageOutreachQualityJudge: would you be comfortable if these outreach drafts were sent in your name?

An outreach draft is a message to a stranger (the editor of another website). A bad one costs reputation, not just
rankings. The off-page stage validates every draft with rules (length, cited evidence ids, the opt-out sentence);
this judge reads a sample the way the recipient would: is every claim true according to the opportunity's evidence,
is it about THEIR page, is it free of pressure, flattery and "link for SEO" talk, and does the report still make
clear that a person must approve it before anything is sent?

Reads (under seo_reports/offpage/, written by off_page_seo/off_page_report_output/off_page_report_writer.py):
    outreach/<opportunity id>.json   one prepared draft: status, channel, contact_route, subject, body,
                                     suggested_resource_url, suggested_anchor, claims [{text, evidence_ids}], writer,
                                     requires_approval, approve_with, prospect
    opportunities.json               `opportunities` [{id, type, prospect_domain, prospect_url, title, rationale,
                                     details, evidence [{id, kind, statement, url}], action, action_reasons, match,
                                     evaluation {risk {level}}}]: the facts each draft may rely on
    summary.json                     `client` {domain, brand, site_type}, `approval_required` (the policy sentence)

Evidence (rubric 'offpage-outreach-quality'):
    client, approval_policy, drafts_total
    samples    [{'draft': {...the draft fields above...},
                 'opportunity': {type, prospect_domain, prospect_url, title, rationale, details, action,
                                 action_reasons, matched_client_page, risk_level, evidence}}]   (opportunity is None
                                                                             when opportunities.json has no such id)

Skipped when no outreach draft was prepared.
"""

from seo_agents.agent_evaluation.evaluation_domain_models import EvaluationCategory
from seo_agents.agent_evaluation.llm_judge_evaluators.base_llm_judge_evaluator import BaseLlmJudgeEvaluator
from seo_agents.agent_evaluation.llm_judge_evaluators.evidence_sampling import (as_dict, as_list, compact_fields,
                                                                                evenly_spread_sample, shorten_text,
                                                                                text_list)

DRAFT_FILES_PATTERN = 'offpage/outreach/*.json'
OPPORTUNITIES_FILE = 'offpage/opportunities.json'
SUMMARY_FILE = 'offpage/summary.json'
DRAFT_PLAIN_FIELDS = ('opportunity_id', 'status', 'channel', 'contact_route', 'subject', 'suggested_resource_url',
                      'suggested_anchor', 'writer', 'requires_approval', 'approve_with', 'prospect')
OPPORTUNITY_PLAIN_FIELDS = ('type', 'prospect_domain', 'prospect_url', 'title', 'action')
EVIDENCE_ROWS = 12
SHORT_FIELD_CHARS = 300


class OffpageOutreachQualityJudge(BaseLlmJudgeEvaluator):
    name = 'offpage_outreach_quality_judge'
    rubric_name = 'offpage-outreach-quality'
    category = EvaluationCategory.OUTPUT_QUALITY
    stage = 'offpage'
    description = 'Are the outreach drafts truthful, personalised, non-spammy and clearly waiting for human approval?'

    def evidence_missing_reason(self, run):
        if not run.report_files(DRAFT_FILES_PATTERN):
            return 'no outreach draft was prepared (seo_reports/' + DRAFT_FILES_PATTERN + ')'
        return None

    def collect_evidence(self, run):
        draft_files = run.report_files(DRAFT_FILES_PATTERN)
        opportunities = self.opportunities_by_id(run)
        samples = []
        for relative_path in evenly_spread_sample(draft_files, self.sample_size()):
            draft = as_dict(run.read_report_json(relative_path))
            if draft.get('body'):
                samples.append({'draft': self.draft_facts(draft),
                                'opportunity': self.opportunity_facts(opportunities.get(str(draft.get('opportunity_id'))))})
        if not samples:
            return None
        summary = as_dict(run.read_report_json(SUMMARY_FILE))
        return {'client': compact_fields(summary.get('client')), 'approval_policy': summary.get('approval_required'),
                'drafts_total': len(draft_files), 'samples': samples}

    @staticmethod
    def opportunities_by_id(run):
        rows = as_list(as_dict(run.read_report_json(OPPORTUNITIES_FILE)).get('opportunities'))
        return {str(row.get('id')): row for row in rows if isinstance(row, dict)}

    # ------------------------------------------------------------------ one sample
    def draft_facts(self, draft):
        facts = {key: draft.get(key) for key in DRAFT_PLAIN_FIELDS if draft.get(key) is not None}
        facts['body'] = shorten_text(draft.get('body'), self.chars_per_sample() // 2)
        facts['claims'] = [{'text': shorten_text(claim.get('text'), SHORT_FIELD_CHARS),
                            'evidence_ids': as_list(claim.get('evidence_ids'))[:6]}
                           for claim in as_list(draft.get('claims'))[:10] if isinstance(claim, dict)]
        return facts

    @staticmethod
    def opportunity_facts(opportunity):
        """The facts the draft was allowed to use (None when the opportunity is not in opportunities.json)."""
        if not isinstance(opportunity, dict):
            return None
        facts = {key: opportunity.get(key) for key in OPPORTUNITY_PLAIN_FIELDS if opportunity.get(key) is not None}
        risk = as_dict(as_dict(opportunity.get('evaluation')).get('risk'))
        evidence_rows = [row for row in as_list(opportunity.get('evidence')) if isinstance(row, dict)]
        facts.update({'rationale': shorten_text(opportunity.get('rationale'), SHORT_FIELD_CHARS * 2),
                      'details': compact_fields(opportunity.get('details'), SHORT_FIELD_CHARS, 5),
                      'action_reasons': text_list(opportunity.get('action_reasons'), 5, SHORT_FIELD_CHARS),
                      'matched_client_page': as_dict(opportunity.get('match')).get('page_url'),
                      'risk_level': risk.get('level'),
                      'evidence': [{'id': row.get('id'), 'kind': row.get('kind'), 'url': row.get('url'),
                                    'statement': shorten_text(row.get('statement'), SHORT_FIELD_CHARS)}
                                   for row in evidence_rows[:EVIDENCE_ROWS]]})
        return facts
