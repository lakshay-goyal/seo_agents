"""Check 11 (deterministic): after content is generated, verify every proposed claim against the page facts, check
helpfulness (intent + questions answered, competitor gaps closed) and freshness, and record a per-page quality verdict.

Each model-written change gets a verdict (page_change_proposals.fact_check_verdict), returned under
FACT_CHECK_VERDICTS of this check's result; PageChangeProposals applies them in the QA check. An unsupported claim
(numbers or names not in the facts, or sentences whose content words are mostly absent from the facts) blocks the change
until the owner confirms it; a `[VERIFY: ...]` placeholder makes it `needs_input`. This check never edits another
check's result.
"""

from __future__ import annotations

import re

from seo_agents.seo_optimization.change_proposals import change_operations
from seo_agents.seo_optimization.change_proposals import page_change_proposals
from seo_agents.seo_optimization.change_proposals.change_field_meanings import makes_claims_about_the_client
from seo_agents.seo_optimization.content_validation import keyword_coverage_checks
from seo_agents.seo_optimization.content_validation import number_grounding
from seo_agents.seo_optimization.content_validation import text_tokenization
from seo_agents.seo_optimization.content_validation.content_policy import PAGE_CONTENT_LIMITS
from seo_agents.seo_optimization.content_validation.number_grounding import FOUR_DIGIT_YEAR_IN_TEXT
from seo_agents.seo_optimization.content_validation.text_tokenization import strings_in
from seo_agents.seo_optimization.seo_check_framework.base_seo_check import BaseSeoCheck, check_result
from seo_agents.seo_optimization.seo_check_framework.page_context import PageContext

# ====================================================================== 11. fact-check + freshness (deterministic)
FRESH_CONTEXT = re.compile(r'(?i)(©|copyright|updated|as of|latest|since|in (19|20)\d\d|current|new|this year)')
SKIP_STRING_KEYS = {'@id', '@type', 'url', 'src', 'href', '@context', 'image', 'logo', 'item', 'sameAs', 'dateModified', 'email',
                    'isPartOf', 'mainEntityOfPage', 'inLanguage'}
MIN_CLAIM_TOKENS = 5


def sentences_of(texts):
    return [x.strip() for t in texts for x in re.split(r'(?<=[.!?:])\s+', number_grounding.VERIFY.sub(' ', text_tokenization.strip_markup(t))) if x.strip()]


def keyword_tokens(ctx):
    """Words a sentence may use without counting as a new claim: the target keywords, brand and entities."""
    kw, intent = ctx.target_keywords(), ctx.intent()
    phrases = [kw['primary'] or ''] + kw['secondary'] + kw['questions'] + kw['conversational'] + kw['short_tail']
    phrases += [ctx.brand_name() or ''] + list(intent.get('entities') or [])
    return set().union(*(text_tokenization.content_tokens(p) for p in phrases)) if phrases else set()


def stale_years(texts, run_year):
    return [{'text': t[:160], 'year': int(mt.group(0))} for t in texts for mt in FOUR_DIGIT_YEAR_IN_TEXT.finditer(t)
            if int(mt.group(0)) < run_year - 2 and FRESH_CONTEXT.search(t)]


def verify_change(change, ctx, corpus_words, corpus_tokens, allowed_tokens, allowed):
    texts = list(strings_in(change.get('value'), SKIP_STRING_KEYS))
    joined = ' '.join(texts)
    sentences = sentences_of(texts)
    numbers_bad = number_grounding.ungrounded_numbers(joined, ctx['corpus'], allowed)
    capitalised = [w for s in sentences for w in re.findall(r'\b[A-Z][A-Za-z0-9]{2,}\b', s.split(' ', 1)[-1] if ' ' in s else '')]
    terms = sorted({t for t in capitalised if t.lower() not in corpus_words and t.lower() not in text_tokenization.CONTENT_CHECK_STOPWORDS})
    unsupported = []
    if makes_claims_about_the_client(change['field']):
        for sentence in sentences:
            if len(text_tokenization.content_tokens(sentence)) < MIN_CLAIM_TOKENS:
                continue
            ratio, missing = keyword_coverage_checks.support_ratio(sentence, corpus_tokens, allowed_tokens)
            if ratio < PAGE_CONTENT_LIMITS['CLAIM_SUPPORT_MIN'][1]:
                unsupported.append({'sentence': sentence[:200], 'support': ratio, 'not_in_facts': missing[:10]})
    return {'needs_verification': numbers_bad, 'unverified_terms': terms[:15], 'unsupported_claims': unsupported,
            'placeholders': number_grounding.VERIFY.findall(joined)}


def helpfulness(ctx, proposed_text):
    """Does the proposed content answer the primary intent and each question, and close the competitors' gaps?"""
    kw, plan = ctx.target_keywords(), ctx.page_plan()
    current = ctx.keyword_placement_measurements()
    answer = plan.get('direct_answer') or ''
    primary = kw['primary']
    wanted = text_tokenization.content_tokens(primary or '')
    primary_answered = bool(answer) and bool(wanted) and len(wanted & text_tokenization.content_tokens(answer)) / len(wanted) >= 0.6
    headings = [s.get('heading') or '' for s in plan.get('sections') or []] + [q.get('question') or '' for q in plan.get('faq') or []] \
        + [o.get('text') or '' for o in plan.get('outline') or []]
    unanswerable = {u.get('question') for u in plan.get('unanswerable') or [] if isinstance(u, dict)}
    questions = {}
    for q in kw['questions']:
        if (current.get('questions_current') or {}).get(q, {}).get('answered'):
            questions[q] = 'answered (current page)'
        elif q in (plan.get('questions_covered') or {}) or any(keyword_coverage_checks.covers_question(q, h, ignore=ctx.brand_and_entity_names()) for h in headings):
            questions[q] = 'answered (proposed)'
        elif q in unanswerable:
            questions[q] = 'needs owner facts'
        else:
            questions[q] = 'unanswered'
    have = text_tokenization.content_tokens(proposed_text)
    gaps = {}
    for gap in kw['content_gaps']:
        tokens = text_tokenization.content_tokens(gap)
        gaps[gap] = bool(tokens) and len(tokens & have) / len(tokens) >= 0.5
    return {'primary_intent_answered': primary_answered, 'questions': questions,
            'content_gaps_addressed': [g for g, ok in gaps.items() if ok], 'content_gaps_open': [g for g, ok in gaps.items() if not ok]}


def verdict(blocked, help_, stale, plan_done):
    reasons = []
    if blocked:
        reasons.append(f'{len(blocked)} change(s) blocked: claims not supported by the page facts')
    if not plan_done:
        reasons.append('no page plan (content was not generated)')
    elif not help_['primary_intent_answered']:
        reasons.append('the direct answer does not address the primary keyword/intent')
    unanswered = [q for q, s in help_['questions'].items() if s == 'unanswered']
    if unanswered:
        reasons.append('questions not answered: ' + '; '.join(unanswered[:5]))
    if [q for q, s in help_['questions'].items() if s == 'needs owner facts']:
        reasons.append('some questions need facts from the owner')
    if help_['content_gaps_open']:
        reasons.append('competitor topics not covered: ' + '; '.join(help_['content_gaps_open'][:5]))
    if stale:
        reasons.append('outdated years in freshness-sensitive copy')
    if blocked or not plan_done or not help_['primary_intent_answered']:
        label = 'fail'
    elif reasons:
        label = 'needs_work'
    else:
        label = 'pass'
    return {'verdict': label, 'reasons': reasons}


def checks_written_by_model():
    """Names of the checks whose changes carry model-written text (only those are fact-checked)."""
    from seo_agents.seo_optimization.seo_check_framework.seo_check_factory import SeoCheckFactory  # factory imports this module
    return {check_class.name for check_class in SeoCheckFactory().check_classes_in_run_order() if check_class.uses_model}


def verify_model_written_changes(ctx):
    """A verdict for every model-written change of the earlier checks (evidence: needs_verification,
    unverified_terms, unsupported_claims, placeholders) plus the client inputs they need.
    Returns (verdicts, claims report, client inputs, blocked change ids, every proposed text)."""
    corpus = ctx['corpus']
    corpus_words = set(re.findall(r'[a-z0-9]+', corpus.lower()))
    corpus_tokens = text_tokenization.content_tokens(corpus)
    allowed_tokens = keyword_tokens(ctx)
    allowed = ctx.numbers_allowed_without_source()
    verdicts, report, inputs, blocked, proposed_texts = [], [], [], [], []
    written_by_model = checks_written_by_model()
    for check, res in ctx.earlier_results.items():
        if check not in written_by_model:
            continue
        for index, change in enumerate((res or {}).get('changes') or []):
            found = verify_change(change, ctx, corpus_words, corpus_tokens, allowed_tokens, allowed)
            proposed_texts += list(strings_in(change.get('value'), SKIP_STRING_KEYS))
            if found['needs_verification'] or found['unverified_terms'] or found['unsupported_claims']:
                # Unsupported claim: flagged and the change is blocked until the owner confirms it.
                outcome = page_change_proposals.CLAIM_UNSUPPORTED
                blocked.append(change['id'])
                report.append({'change': change['id'], 'field': change['field'], 'numbers': found['needs_verification'],
                               'terms': found['unverified_terms'], 'unsupported': found['unsupported_claims']})
                inputs.append(change_operations.client_input(ctx, 'Confirm or correct before applying: ' + '; '.join(
                    found['needs_verification'] + found['unverified_terms']
                    + [u['sentence'][:80] for u in found['unsupported_claims']])[:300], change=change['id'], field=change['field']))
            elif found['placeholders']:
                outcome = page_change_proposals.CLAIM_HAS_PLACEHOLDER
            else:
                outcome = page_change_proposals.CLAIM_SUPPORTED
            verdicts.append(page_change_proposals.fact_check_verdict(check, index, change, found, outcome))
            inputs += [change_operations.client_input(ctx, p, change=change['id'], field=change['field']) for p in found['placeholders']]
    return verdicts, report, inputs, blocked, proposed_texts


def future_years(proposed_texts, run_year):
    """Years after the run year in the proposed copy (outside `[VERIFY: ...]` placeholders)."""
    return sorted({int(m.group(0)) for t in proposed_texts for m in FOUR_DIGIT_YEAR_IN_TEXT.finditer(number_grounding.VERIFY.sub(' ', t)) if int(m.group(0)) > run_year})


def freshness_advice(ctx, run_year, stale, stale_proposed, future):
    """Advice for outdated years in the current copy, and for outdated / future years in the proposed copy."""
    advice = []
    if stale:
        advice.append(change_operations.advice(ctx, 'fact_check', 'content.freshness', f'Outdated years in freshness-sensitive copy (as of {run_year})',
                                 impact='low', evidence=stale))
    if stale_proposed or future:
        advice.append(change_operations.advice(ctx, 'fact_check', 'content.freshness.proposed',
                                 'Proposed copy mentions outdated or future years; confirm them before applying', impact='medium',
                                 evidence={'stale': stale_proposed, 'future_years': future}))
    return advice


def publication_date_changes(ctx):
    """An article without an observed date gets a `[VERIFY: publication date]` <time> under its title and a client input.
    Returns (changes, client inputs); both empty for other pages (personal/home pages do not get a "Last updated" line)."""
    changes, inputs = [], []
    has_date = any(s.get('signal') == 'dates' and s.get('status') == 'observed' for s in ctx['eeat_observed'])
    if ctx.page_type() == 'article' and not has_date:
        anchor = ctx.first_page_specific_edit(heading=True)
        changes.append(change_operations.make_change(ctx, 'fact_check', 'freshness.published', None, '[VERIFY: publication date]',
                                       target=change_operations.target_of(anchor, placement='under the post title') if anchor else None, op='insert_node',
                                       confidence=0.6, html='<time datetime="[VERIFY]">[VERIFY: publication date]</time>',
                                       rationale='Visible publication/updated date for a post (mirrored in BlogPosting dates)', status='needs_input'))
        inputs.append(change_operations.client_input(ctx, 'Publication date for this post', change=changes[-1]['id'], field='freshness.published'))
    return changes, inputs


def check_fact_check(ctx, prior, writer=None):
    ctx = PageContext.of(ctx, prior)
    verdicts, report, inputs, blocked, proposed_texts = verify_model_written_changes(ctx)
    run_year = int(ctx['run_date'][:4])
    stale = stale_years(ctx['copy'], run_year)
    stale_proposed = stale_years(proposed_texts, run_year)
    future = future_years(proposed_texts, run_year)
    advice = freshness_advice(ctx, run_year, stale, stale_proposed, future)
    changes, date_inputs = publication_date_changes(ctx)
    inputs += date_inputs
    help_ = helpfulness(ctx, ' '.join(proposed_texts))
    if help_['content_gaps_open']:
        advice.append(change_operations.advice(ctx, 'fact_check', 'content.depth', 'Topics competitors cover that the page and the proposal do not',
                                 impact='medium', evidence=help_['content_gaps_open']))
    plan_done = ctx.page_plan_finished()
    quality = {**verdict(blocked, help_, stale + stale_proposed + [{'year': y} for y in future], plan_done),
               'blocked_changes': blocked, 'helpfulness': help_, 'keyword_source': ctx.target_keywords()['source']}
    result = check_result(data={'claims_report': report, 'stale': stale, 'stale_proposed': stale_proposed, 'future_years': future,
                        'quality': quality,
                        'policy': 'numbers (digits and spelled-out) and names must appear in the visible text/data JSON, and each '
                                  'proposed sentence needs most of its content words in the page facts; otherwise the change is '
                                  'blocked and the owner confirms it (client_inputs)'},
                  changes=changes, advice=advice, client_inputs=inputs)
    result[page_change_proposals.FACT_CHECK_VERDICTS] = verdicts
    return result


class FactCheckFreshnessCheck(BaseSeoCheck):
    """Check: Verify every proposed claim (blocks unsupported ones), helpfulness, freshness, per-page quality verdict (deterministic)."""

    name = 'fact_check'
    skill = 'fact-check-freshness'
    seo_category = 'quality_assurance'
    uses_model = False
    depends_on = ()

    def run(self, ctx, prior, writer):
        return check_fact_check(ctx, prior, writer)
