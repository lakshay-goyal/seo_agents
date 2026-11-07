"""HowTo and FAQ facts: visible ordered steps and visible question/answer pairs (plan content first)."""

from __future__ import annotations

import re

from seo_agents.seo_optimization.json_ld_structured_data.json_ld_vocabulary import UNFILLED_TEMPLATE_PLACEHOLDER, lowercase_unicode_words_without_tags, plain_text
from seo_agents.seo_optimization.json_ld_structured_data.visible_page_facts.page_text_facts import clean_label

STEP_HEADING = re.compile(r'(?i)\b(how to|how do|steps?|getting started|get started|set ?up|install(?:ation)?|guide|'
                          r'tutorial|walkthrough|process|quick ?start|onboarding)\b')
STEP_PREFIX = re.compile(r'(?i)^\s*(?:step\s*)?(\d{1,2})\s*[.:)\-–]\s*')


def _list_items(blocks):
    return [t for tag, t in blocks if tag in ('li', 'dd') and t]


def steps(ctx, plan=None, *, how_to=False):
    """A visible how-to: {name, steps: [text]} from an ordered list under a step-like heading (plan sections first,
    since they will be visible once the proposal lands), or numbered "Step N" paragraphs. `how_to`: the whole page is a
    how-to (title says so), so any ordered list counts; otherwise a ranked list is not mistaken for steps."""
    for s in (plan or {}).get('sections') or []:
        if not (how_to or STEP_HEADING.search(s.get('heading') or '')):
            continue
        for b in s.get('blocks') or []:
            items = [plain_text(i) for i in b.get('items') or [] if isinstance(i, str) and i.strip()]
            if b.get('tag') == 'ol' and len(items) >= 2 and not any(UNFILLED_TEMPLATE_PLACEHOLDER.search(i) for i in items):
                return {'name': clean_label(s.get('heading')), 'steps': items}
    for s in ctx.get('sections') or []:
        heading = s.get('heading') or ''
        blocks = [(b.get('tag'), plain_text(b.get('text'))) for b in s.get('blocks') or [] if b.get('text')]
        numbered = [STEP_PREFIX.sub('', t) for _tag, t in blocks if STEP_PREFIX.match(t) and re.match(r'(?i)\s*step', t)]
        items = _list_items(blocks)
        if STEP_HEADING.search(heading) and len(items) >= 2:
            return {'name': clean_label(heading), 'steps': [STEP_PREFIX.sub('', i) for i in items]}
        if len(numbered) >= 2:
            return {'name': clean_label(heading) or None, 'steps': numbered}
    return None


def questions(ctx, plan=None, *, min_answer_words=8):
    """Visible Q&A: the plan FAQ (rendered verbatim) + question-shaped H2/H3 (or dt) followed by an answer."""
    out, seen = [], set()

    def add(question, answer):
        question, answer = plain_text(question), plain_text(answer)
        if not question.endswith('?') or len(answer.split()) < min_answer_words or UNFILLED_TEMPLATE_PLACEHOLDER.search(question + answer):
            return
        if lowercase_unicode_words_without_tags(question) not in seen:
            seen.add(lowercase_unicode_words_without_tags(question))
            out.append({'question': question, 'answer': answer})

    for q in (plan or {}).get('faq') or []:
        if isinstance(q, dict):
            add(q.get('question') or '', q.get('answer') or '')
    for s in ctx.get('sections') or []:
        blocks = [b for b in s.get('blocks') or [] if b.get('text')]
        if s.get('heading') and (s.get('level') or 2) in (2, 3, 4) and blocks:
            answer = next((b['text'] for b in blocks if b.get('tag') in ('p', 'dd', 'div', 'section', None)), None)
            if answer:
                add(s['heading'], answer)
        for i, b in enumerate(blocks[:-1]):  # dt/dd pairs and accordions (<details><summary>Q?</summary>answer)
            nxt = blocks[i + 1]
            if (b.get('tag') == 'dt' and nxt.get('tag') == 'dd') or \
                    (b.get('tag') in ('summary', 'button') and nxt.get('tag') in ('p', 'div', 'dd', 'li')):
                add(b['text'], nxt['text'])
    return out
