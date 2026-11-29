"""Validates the model's keyword candidates for one page (shape, kind/tail/intent, needs, language, duplicates).

The numeric limits live in `KEYWORD_GENERATION_LIMITS` (keyword_generation_limits.py) and are rendered into the prompts ({{NAME}}
placeholders), so the prompt and the validator can never disagree. A validator either returns clean objects or
raises ValueError with a message the repair loop sends back to the model.

Candidate policy:
  * hard failure (raise -> repair turn): answer shape, any metric field / numeric value, an invalid page intent,
    a needed kind left uncovered, or more than MAX_INVALID_RATIO of the candidates invalid;
  * otherwise invalid candidates are dropped (listed in `CandidateBatch.dropped`) and the valid ones returned.
    Repeats (already accepted/rejected keywords, duplicates) never count toward the invalid ratio.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from functools import cached_property
import math
import re

from seo_agents.keyword_research.keyword_domain_models import (BusinessProfile, Intent, KeywordCandidate, KeywordKind,
                                                               PageBrief, Source, Tail)
from seo_agents.keyword_research.keyword_candidate_generation.keyword_generation_limits import KEYWORD_GENERATION_LIMITS
from seo_agents.keyword_research.keyword_candidate_generation.keyword_text_checks import (competitor_terms, contains_phrase,
                                                                                         matches_language, normalize_keyword,
                                                                                         reads_as_question, keyword_word_count)
from seo_agents.keyword_research.keyword_candidate_generation.metric_field_guard import metric_errors
from seo_agents.shared.workflow_support.ordered_rule_chain import first_matching_rule

KINDS = [k.value for k in KeywordKind]
KEYWORD_INTENT_VALUES = [i.value for i in Intent]
TAILS = [t.value for t in Tail]
NEED_KEYS = KINDS + ['short_tail']
CANDIDATE_FIELDS = {'keyword', 'kind', 'tail', 'intent', 'rationale', 'adapted_from'}

# Which candidate intents a page with a given intent can satisfy (the page decides, not the keyword).
COMPATIBLE_INTENTS = {
    'informational': {'informational', 'commercial'},
    'commercial': {'commercial', 'informational', 'transactional'},
    'transactional': {'transactional', 'commercial'},
    'navigational': {'navigational', 'informational', 'commercial'},
    'local': {'local', 'commercial', 'transactional'},
}
# Page intents that are plausible for a page type (unknown / generic page types allow every intent).
CANDIDATE_INTENTS_BY_PAGE_TYPE = {
    'article': {'informational', 'commercial'},
    'blog': {'informational', 'commercial'},
    'post': {'informational', 'commercial'},
    'docs': {'informational'},
    'guide': {'informational', 'commercial'},
    'product': {'transactional', 'commercial'},
    'pricing': {'transactional', 'commercial'},
    'checkout': {'transactional'},
    'contact': {'navigational', 'local', 'transactional'},
    'location': {'local', 'navigational', 'transactional'},
}
URL_PATTERN = re.compile(r'https?://|www\.|\b[\w-]+\.(?:com|net|org|io|co|dev|app|ai|uk|de|in|us|shop|store|xyz)\b')


@dataclass
class CandidateBatch:
    candidates: list[KeywordCandidate]
    page_intent: str
    dropped: list[str] = field(default_factory=list)   # per-candidate errors of dropped candidates


def clean_needs(needs):
    return {key: max(0, int((needs or {}).get(key) or 0)) for key in NEED_KEYS}


def allowed_page_intents(page_type):
    return CANDIDATE_INTENTS_BY_PAGE_TYPE.get(str(page_type or '').strip().lower(), set(KEYWORD_INTENT_VALUES))


class CandidateUnderReview:
    """One raw candidate (a dict with a non-empty keyword) plus what the rules compare it with. Derived values (word
    count, competitor brand, ...) are computed on first use, so each rule reads exactly what the old if-chain read."""

    def __init__(self, item, raw, *, page, needs, blocked, seen, competitor_brands, adaptable, page_intent):
        self.item, self.raw = item, raw
        self.keyword = normalize_keyword(raw)
        self.label = f'"{self.keyword}"'
        self.page, self.needs, self.blocked, self.seen = page, needs, blocked, seen
        self.competitor_brands, self.adaptable, self.page_intent = competitor_brands, adaptable, page_intent

    @cached_property
    def unknown_fields(self):
        return set(self.item) - CANDIDATE_FIELDS

    @cached_property
    def kind(self):
        return self.item.get('kind')

    @cached_property
    def tail(self):
        return self.item.get('tail')

    @cached_property
    def intent(self):
        return self.item.get('intent')

    @cached_property
    def words(self):
        return keyword_word_count(self.keyword)

    @cached_property
    def max_words(self):
        return KEYWORD_GENERATION_LIMITS['CONVERSATIONAL_MAX_WORDS'] if self.kind == 'conversational' else KEYWORD_GENERATION_LIMITS['MAX_WORDS']

    @property
    def is_short_tail(self):
        return self.words <= KEYWORD_GENERATION_LIMITS['SHORT_TAIL_MAX_WORDS']

    @cached_property
    def competitor_brand(self):
        return next((term for term in self.competitor_brands if contains_phrase(self.keyword, term)), None)

    @cached_property
    def rationale(self):
        return self.item.get('rationale')

    @cached_property
    def adapted_from(self):
        return self.item.get('adapted_from')


@dataclass(frozen=True)
class CandidateRule:
    """One validity rule: matches(candidate) -> truthy when the candidate breaks it; message(candidate) says why."""

    name: str
    matches: Callable[[CandidateUnderReview], object]
    message: Callable[[CandidateUnderReview], str]


CANDIDATE_RULES_IN_PRIORITY_ORDER = (
    CandidateRule('unknown fields', matches=lambda c: c.unknown_fields,
                  message=lambda c: f'{c.label}: unknown fields {sorted(c.unknown_fields)}'),
    CandidateRule('kind', matches=lambda c: c.kind not in KINDS, message=lambda c: f'{c.label}: kind must be one of {KINDS}'),
    CandidateRule('tail', matches=lambda c: c.tail not in TAILS, message=lambda c: f'{c.label}: tail must be one of {TAILS}'),
    CandidateRule('intent', matches=lambda c: c.intent not in KEYWORD_INTENT_VALUES,
                  message=lambda c: f'{c.label}: intent must be one of {KEYWORD_INTENT_VALUES}'),
    CandidateRule('too many words', matches=lambda c: c.words > c.max_words,
                  message=lambda c: f'{c.label}: {c.words} words, max {c.max_words} for {c.kind}'),
    CandidateRule('short tail not requested', matches=lambda c: c.is_short_tail and c.needs['short_tail'] <= 0,
                  message=lambda c: f'{c.label}: {c.words} words is short tail, which was not requested; use >= {KEYWORD_GENERATION_LIMITS["LONG_TAIL_MIN_WORDS"]} words'),
    CandidateRule('short tail kind', matches=lambda c: c.is_short_tail and c.kind not in ('primary', 'secondary'),
                  message=lambda c: f'{c.label}: short tail is only allowed for primary/secondary'),
    CandidateRule('short tail label', matches=lambda c: c.is_short_tail and c.tail != 'short',
                  message=lambda c: f'{c.label}: {c.words} words must have tail "short"'),
    CandidateRule('long tail label', matches=lambda c: not c.is_short_tail and c.tail != 'long',
                  message=lambda c: f'{c.label}: {c.words} words must have tail "long"'),
    CandidateRule('kind not needed', matches=lambda c: c.needs.get(c.kind, 0) <= 0 and not (c.tail == 'short' and c.needs['short_tail'] > 0),
                  message=lambda c: f'{c.label}: kind "{c.kind}" is not needed this iteration (needs: {c.needs})'),
    CandidateRule('already judged', matches=lambda c: c.keyword in c.blocked,
                  message=lambda c: f'{c.label}: already accepted or rejected; never re-propose it'),
    CandidateRule('duplicate', matches=lambda c: c.keyword in c.seen, message=lambda c: f'{c.label}: duplicate'),
    CandidateRule('URL or domain', matches=lambda c: URL_PATTERN.search(c.keyword) or URL_PATTERN.search(c.raw.lower()),
                  message=lambda c: f'{c.label}: URLs and domains are not keywords'),
    CandidateRule('competitor brand', matches=lambda c: c.competitor_brand,
                  message=lambda c: f'{c.label}: contains competitor brand "{c.competitor_brand}"'),
    CandidateRule('page language', matches=lambda c: not matches_language(c.keyword, c.page.lang),
                  message=lambda c: f'{c.label}: not in the page language ({c.page.lang})'),
    CandidateRule('question wording', matches=lambda c: c.kind == 'question' and not reads_as_question(c.raw, c.keyword, c.page.lang),
                  message=lambda c: f'{c.label}: a question keyword must read as a question (who/what/how/why/which/can/is ...)'),
    CandidateRule('intent the page cannot satisfy', matches=lambda c: c.intent not in COMPATIBLE_INTENTS[c.page_intent],
                  message=lambda c: (f'{c.label}: intent "{c.intent}" cannot be satisfied by a {c.page_intent} page '
                                     f'(allowed: {sorted(COMPATIBLE_INTENTS[c.page_intent])})')),
    CandidateRule('rationale missing', matches=lambda c: not isinstance(c.rationale, str) or not c.rationale.strip(),
                  message=lambda c: f'{c.label}: rationale is required'),
    CandidateRule('rationale too long', matches=lambda c: len(c.rationale.strip()) > KEYWORD_GENERATION_LIMITS['RATIONALE_MAX_CHARS'],
                  message=lambda c: f'{c.label}: rationale must be <= {KEYWORD_GENERATION_LIMITS["RATIONALE_MAX_CHARS"]} chars'),
    CandidateRule('adapted_from unknown', matches=lambda c: c.adapted_from not in (None, '') and (
                      not isinstance(c.adapted_from, str) or normalize_keyword(c.adapted_from) not in c.adaptable),
                  message=lambda c: f'{c.label}: adapted_from must be one of competitor_keywords (or null)'),
)


def candidate_error(item, *, page, needs, blocked, seen, competitor_brands, adaptable, page_intent):
    """(normalized keyword, error or None) for one raw candidate: the shape checks, then
    CANDIDATE_RULES_IN_PRIORITY_ORDER (the first broken rule gives the error)."""
    if not isinstance(item, dict):
        return None, 'candidate must be an object'
    raw = item.get('keyword')
    if not isinstance(raw, str) or not raw.strip():
        return None, 'keyword must be a non-empty string'
    candidate = CandidateUnderReview(item, raw, page=page, needs=needs, blocked=blocked, seen=seen,
                                     competitor_brands=competitor_brands, adaptable=adaptable, page_intent=page_intent)
    rule = first_matching_rule(CANDIDATE_RULES_IN_PRIORITY_ORDER, candidate)
    return candidate.keyword, rule.message(candidate) if rule else None


def validate_candidates(answer, *, page: PageBrief, business: BusinessProfile, needs, competitor_keywords=(),
                        blocked=(), limit=25, iteration=0):
    """Answer {'page_intent', 'candidates': [...]} -> CandidateBatch; raises ValueError for the repair loop."""
    if not isinstance(answer, dict):
        raise ValueError('answer must be a JSON object')
    needs = clean_needs(needs)
    errors = metric_errors(answer)
    page_intent = answer.get('page_intent')
    if page_intent not in KEYWORD_INTENT_VALUES:
        errors.append(f'"page_intent" must be one of {KEYWORD_INTENT_VALUES}')
    elif page_intent not in allowed_page_intents(page.page_type):
        errors.append(f'"page_intent" {page_intent} does not fit a {page.page_type} page '
                      f'(allowed: {sorted(allowed_page_intents(page.page_type))})')
    items = answer.get('candidates')
    if not isinstance(items, list) or not items:
        errors.append('"candidates" must be a non-empty list')
    if errors:
        raise ValueError('; '.join(errors[:10]))

    blocked = {normalize_keyword(k) for k in blocked}
    adaptable = {normalize_keyword(c.keyword): c for c in competitor_keywords or []}
    brands = competitor_terms(business, competitor_keywords)
    seen, valid, dropped, repeats = set(), [], [], 0
    for item in items:
        keyword, error = candidate_error(item, page=page, needs=needs, blocked=blocked, seen=seen,
                                         competitor_brands=brands, adaptable=adaptable, page_intent=page_intent)
        if error:
            dropped.append(error)
            # Repeats (already accepted/rejected, duplicates) are dropped without forcing a repair turn;
            # coverage below still forces one when they leave a needed kind empty.
            repeats += keyword in blocked or keyword in seen
            continue
        seen.add(keyword)
        adapted = adaptable.get(normalize_keyword(item.get('adapted_from') or ''))
        valid.append(KeywordCandidate(
            keyword=keyword, page_id=page.page_id, kind=KeywordKind(item['kind']),
            source=Source.COMPETITOR_REVERSE if adapted else Source.LLM_SEED, tail=Tail(item['tail']),
            hypothesized_intent=Intent(item['intent']), rationale=item['rationale'].strip(), iteration=iteration,
            competitor_url=adapted.competitor_url if adapted else None))

    problems = []
    invalid = len(dropped) - repeats
    if invalid > math.floor(len(items) * KEYWORD_GENERATION_LIMITS['MAX_INVALID_RATIO']):
        problems.append(f'{invalid} of {len(items)} candidates are invalid')
    wanted = sum(needs[k] for k in KINDS)
    for kind in KINDS:
        if needs[kind] <= 0:
            continue
        have = sum(1 for c in valid if c.kind.value == kind)
        required = needs[kind] if limit >= wanted else 1
        if have < required:
            problems.append(f'need {required} valid "{kind}" candidates, got {have}')
    if needs['short_tail'] > 0 and not any(c.tail is Tail.SHORT for c in valid):
        problems.append('short tail was requested but no valid short-tail candidate was given')
    if problems:
        raise ValueError('; '.join(problems + dropped[:8]))
    return CandidateBatch(candidates=valid[:max(1, limit)], page_intent=page_intent, dropped=dropped)
