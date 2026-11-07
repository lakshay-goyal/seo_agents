"""Plan new blog articles from what users search and what competitors cover (model, 'article-planner').

Topic pool (every item has an id the plan must cite, so each article traces back to real user demand):
    gap        keyword research `content_gaps` of a page (topics competitors cover, the site does not)
    question   researched question keywords (AEO) / the intent check's user questions
    prompt     conversational prompts (GEO)
    paa        People Also Ask questions from the live SERP
    subtopic   sub-topics at least two competitor pages cover (competitor research)
    seed       business seed topics (keyword research business profile)
"""

from __future__ import annotations

from seo_agents.seo_optimization.seo_check_framework.prior_check_result_readers import intent_check_data
from seo_agents.seo_optimization.new_article_generation.article_rules import JSON_STR, JSON_STRS, check_slug
from seo_agents.seo_optimization.content_validation import answer_shape_checks
from seo_agents.seo_optimization.content_validation import text_tokenization

FORMATS = {'guide', 'how-to', 'listicle', 'comparison', 'explainer', 'checklist', 'case-study', 'glossary'}
ARTICLE_SEARCH_INTENTS = {'informational', 'commercial', 'transactional'}
ARTICLE_PLAN_SCHEMA = {'type': 'object', 'required': ['articles'], 'properties': {'articles': {'type': 'array', 'items': {
    'type': 'object',
    'required': ['topic_ids', 'primary_keyword', 'questions', 'search_intent', 'format', 'angle', 'working_title', 'slug'],
    'properties': {'topic_ids': JSON_STRS, 'primary_keyword': JSON_STR, 'secondary_keywords': JSON_STRS, 'questions': JSON_STRS,
                   'search_intent': JSON_STR, 'format': JSON_STR, 'angle': JSON_STR, 'audience': JSON_STR, 'working_title': JSON_STR,
                   'slug': JSON_STR, 'pillar_url': {'type': ['string', 'null']}}}}}}
POOL_LIMIT = 80


def topic_pool(contexts, results, insights, business):
    pool, seen = [], set()

    def add(text, kind, page=None):
        text = ' '.join(str(text or '').split())
        key = text_tokenization.lowercase_ascii_words_without_markup(text)
        if len(text) < 4 or key in seen or len(pool) >= POOL_LIMIT:
            return
        seen.add(key)
        pool.append({'id': f't{len(pool) + 1}', 'text': text, 'kind': kind, 'page': page})

    for pid, ctx in contexts.items():
        plan = ctx.get('keyword_plan') or {}
        intent = intent_check_data((results or {}).get(pid) or {})
        for gap in plan.get('content_gaps') or intent.get('content_gaps') or []:
            add(gap, 'gap', ctx['url'])
        for q in plan.get('questions') or intent.get('user_questions') or []:
            add(q, 'question', ctx['url'])
        for q in plan.get('conversational') or intent.get('conversational') or []:
            add(q, 'prompt', ctx['url'])
        page_insight = (insights or {}).get(pid) or {}
        for q in page_insight.get('people_also_ask') or []:
            add(q, 'paa', ctx['url'])
        for topic in page_insight.get('common_subtopics') or []:
            add(topic['heading'], 'subtopic', ctx['url'])
    for seed in (business or {}).get('seed_topics') or []:
        add(seed, 'seed')
    return pool


def existing_pages(contexts, results):
    rows = []
    for pid, ctx in contexts.items():
        intent = intent_check_data((results or {}).get(pid) or {})
        rows.append({'url': ctx['url'], 'title': ctx.get('title'),
                     'primary': (ctx.get('keyword_plan') or {}).get('primary') or intent.get('primary_query')})
    return rows


def check_plan(answer, *, pool, pages, count, prefix, site_paths, links):
    answer_shape_checks.require_json_keys(answer, 'articles')
    items = answer['articles']
    if not isinstance(items, list) or not 1 <= len(items) <= count:
        raise ValueError(f'articles must list 1-{count} article briefs')
    by_id = {t['id']: t for t in pool}
    questions = {t['text']: t for t in pool if t['kind'] in ('question', 'paa', 'prompt')}
    taken, primaries, out = [], [], []
    for i, a in enumerate(items):
        name = f'articles[{i}]'
        if not isinstance(a, dict):
            raise ValueError(name + ' must be an object')
        ids = a.get('topic_ids')
        if not isinstance(ids, list) or not ids or any(t not in by_id for t in ids):
            raise ValueError(f'{name}.topic_ids must list pool ids (t1, t2, ...) the article serves')
        primary = ' '.join(str(a.get('primary_keyword') or '').lower().split())
        if not 2 <= len(primary.split()) <= 8:
            raise ValueError(f'{name}.primary_keyword must be a 2-8 word search phrase')
        topic_tokens = set().union(*(text_tokenization.content_tokens(by_id[t]['text']) for t in ids))
        own = text_tokenization.content_tokens(primary)
        if not own or len(own & topic_tokens) / len(own) < 0.5:
            raise ValueError(f'{name}.primary_keyword "{primary}" must come from its topics ({[by_id[t]["text"] for t in ids][:3]}): '
                             'at least half of its words must appear in them')
        for page in pages:
            if page.get('primary') and text_tokenization.token_jaccard_similar(primary, page['primary'], 0.7):
                raise ValueError(f'{name}.primary_keyword "{primary}" is already the target of {page["url"]}; pick a topic '
                                 'the site does not cover yet (no cannibalization)')
        if any(text_tokenization.token_jaccard_similar(primary, p, 0.6) for p in primaries):
            raise ValueError(f'{name}.primary_keyword "{primary}" overlaps another planned article')
        primaries.append(primary)
        qs = a.get('questions') or []
        if not isinstance(qs, list) or len(qs) > 6 or any(q not in questions for q in qs):
            raise ValueError(f'{name}.questions must copy up to 6 question/paa/prompt pool texts verbatim')
        if a.get('search_intent') not in ARTICLE_SEARCH_INTENTS:
            raise ValueError(f'{name}.search_intent must be one of {sorted(ARTICLE_SEARCH_INTENTS)}')
        if a.get('format') not in FORMATS:
            raise ValueError(f'{name}.format must be one of {sorted(FORMATS)}')
        path = check_slug(a.get('slug'), primary=primary, prefix=prefix, existing_paths=site_paths, taken=taken)
        taken.append(path)
        pillar = a.get('pillar_url')
        if pillar is not None and pillar not in links:
            raise ValueError(f'{name}.pillar_url must be one of links[].url or null')
        answer_shape_checks.text_length(a.get('angle'), 10, 240, f'{name}.angle')
        answer_shape_checks.text_length(a.get('working_title'), 15, 90, f'{name}.working_title')
        secondary = [' '.join(str(s).lower().split()) for s in a.get('secondary_keywords') or [] if str(s).strip()][:6]
        out.append({'primary_keyword': primary, 'secondary_keywords': secondary, 'questions': qs,
                    'topics': [by_id[t] for t in ids], 'search_intent': a['search_intent'], 'format': a['format'],
                    'angle': a['angle'].strip(), 'audience': str(a.get('audience') or '').strip()[:160],
                    'working_title': a['working_title'].strip(), 'slug': a['slug'], 'url': path, 'pillar_url': pillar})
    return {'articles': out}


class ArticlePlanner:
    """Tool (model): topic pool + site + business -> validated article briefs (skill config/prompts/onpage/article-planner)."""

    skill = 'article-planner'

    def plan(self, writer, *, pool, pages, business, count, prefix, site_paths, links, run_date, lang):
        packet = {'business': business, 'existing_pages': pages, 'pool': pool, 'count': count, 'url_prefix': prefix,
                  'links': [{'url': u, 'title': t} for u, t in links.items()], 'run_date': run_date, 'lang': lang}
        answer, meta = writer.write(self.skill, packet, lambda a: check_plan(
            a, pool=pool, pages=pages, count=count, prefix=prefix, site_paths=site_paths, links=links), ARTICLE_PLAN_SCHEMA)
        return answer['articles'], meta
