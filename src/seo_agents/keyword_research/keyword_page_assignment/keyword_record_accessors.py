"""Read and update one KeywordRecord: its plan slot, final status, metrics, Jev judgment answers, and demotion.

Shared by every keyword_page_assignment collaborator and by the rest of keyword research:
    slot_of() / final_status()   the page loop (JudgeKeywordCandidatesNode, needs_for) and the mapper
    first_non_empty_judge_answer() + *_KEYS, evidence_metric_value()  the report writer (keyword_report_output/) and the plan builder
    keyword_strength()           cannibalization winner, primary ranking and slot order: composite score x alignment
    demote_to_rejected()         turn an accepted record into REJECT with a code and a reason (copies, never shared)
"""

from __future__ import annotations

from dataclasses import replace

from seo_agents.keyword_research.keyword_domain_models import Decision, Intent, KeywordKind, Tail
from seo_agents.keyword_research.keyword_text_normalization import coverage, stemmed_content_token_set

SLOTS = ('primary', 'secondary', 'question', 'conversational', 'short_tail')
INTENT_KEYS = ('user_intent', 'judged_user_intent', 'intent')
SERP_INTENT_KEYS = ('serp_intent', 'serp_dominant_intent')
JOURNEY_KEYS = ('journey_stage', 'journey', 'funnel_stage')


def answer(value):
    """A raw Jev judgment -> its plain answer (judgments may be stored as {'value'|'choice'|'answer': ...})."""
    if isinstance(value, dict):
        for key in ('value', 'choice', 'answer', 'label'):
            if value.get(key) is not None:
                return value[key]
        return None
    return value


def first_non_empty_judge_answer(verdict, keys):
    """The first non-empty Jev answer stored under one of `keys` in the verdict's judgments (None when none)."""
    if verdict is None:
        return None
    for key in keys:
        found = answer((verdict.judgments or {}).get(key))
        if found not in (None, ''):
            return found
    return None


def as_intent(value):
    if isinstance(value, Intent):
        return value
    try:
        return Intent(str(value).strip().lower())
    except ValueError:
        return None


def slot_of(record):
    """Which plan slot an accepted record fills ('primary' | ... | 'short_tail'), None when not accepted."""
    verdict = record.verdict
    if verdict is None or verdict.decision != Decision.ACCEPT:
        return None
    kind = verdict.assigned_kind or record.candidate.kind
    if kind == KeywordKind.PRIMARY:
        return 'primary'
    if kind == KeywordKind.SECONDARY and record.candidate.tail == Tail.SHORT:
        return 'short_tail'
    return kind.value


def final_status(record):
    if record.final_status == 'unevaluated':
        return 'unevaluated'
    slot = slot_of(record)
    if slot:
        return slot
    if record.verdict is not None and record.verdict.decision == Decision.REVIEW:
        return 'review'
    return 'rejected'


def evidence_metric_value(record, name):
    """The record's evidence value for metric `name` (e.g. 'search_volume'); None without evidence."""
    return record.evidence.value(name) if record.evidence is not None else None


def page_tokens(page):
    return stemmed_content_token_set(' '.join([page.title or '', page.description or ''] + list(page.headings) + list(page.copy)))


def keyword_strength(record, corpora):
    """composite_score x content_alignment (token coverage of the page when unknown, 0.5 when even that is unknown)."""
    score = record.verdict.composite_score if record.verdict and record.verdict.composite_score is not None else 0.0
    alignment = evidence_metric_value(record, 'content_alignment')
    if alignment is None:
        alignment = coverage(record.candidate.keyword, corpora.get(record.candidate.page_id, set()))
    return score * (alignment if alignment is not None else 0.5)


def demote_to_rejected(record, code, reason, *, mapped_page_id=None):
    """Turn the record into a REJECT: add `code` and `reason` to a copy of its verdict, set mapped_page_id and
    final_status 'rejected'."""
    verdict = record.verdict
    record.verdict = replace(verdict, decision=Decision.REJECT, rejection_codes=list(verdict.rejection_codes) + [code],
                             reasons=list(verdict.reasons) + [reason])
    record.mapped_page_id = mapped_page_id
    record.final_status = 'rejected'
