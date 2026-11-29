"""Write one new blog article from a brief + competitor research (model, 'article-writer'); ArticleValidator checks it."""

from __future__ import annotations

from seo_agents.seo_optimization.new_article_generation.article_validator import ArticleValidator


class ArticleWriter:
    """Tool (model): brief + research -> validated article (skill config/prompts/onpage/article-writer)."""

    skill = 'article-writer'

    def __init__(self, validator_class=ArticleValidator, content_writer_class=None):
        self.validator_class = validator_class          # builds the per-article validator (rules + repair feedback)
        # Rebuilds a writer that has fewer than 4 attempts; None = ContentWriter, imported on first use (import cycle).
        self.content_writer_class = content_writer_class

    def writer_with_four_attempts(self, writer):
        """A full article needs one more repair turn than a page plan: a writer with fewer than 4 attempts is rebuilt
        (same model factory and tier) with 4; any other writer is returned unchanged."""
        if getattr(writer, 'attempts', 4) < 4:
            content_writer_class = self.content_writer_class
            if content_writer_class is None:
                from seo_agents.seo_optimization.llm_content_writer.content_writer import ContentWriter
                content_writer_class = ContentWriter
            return content_writer_class(writer.factory, writer.tier, 4)
        return writer

    def write(self, writer, brief, *, research, links, assets, corpus, client_facts, business, run_date, other_titles, brand,
              lang='en'):
        validate = self.validator_class(brief, research=research, links=links, assets=assets, corpus=corpus, run_date=run_date,
                                    other_titles=other_titles, brand=brand)
        patterns = research.get('patterns') or {}
        packet = {
            'brief': {k: brief.get(k) for k in ('primary_keyword', 'secondary_keywords', 'questions', 'search_intent', 'format',
                                                'angle', 'audience', 'working_title', 'slug', 'url', 'pillar_url')},
            'topics': [t['text'] for t in brief.get('topics') or []],
            'run_date': run_date, 'lang': lang, 'brand': brand, 'business': business,
            'competitors': research.get('pages') or [],
            'patterns': {k: patterns.get(k) for k in ('pages', 'word_count', 'h2', 'formats', 'images_median', 'common_subtopics',
                                                      'question_headings', 'freshness', 'schema_types', 'benchmarks')},
            'title_inspiration': {'titles': research.get('titles') or [], 'patterns': patterns.get('title_patterns'),
                                  'people_also_ask': ((research.get('serp') or {}).get('people_also_ask') or [])[:8]},
            'sources': [{k: s.get(k) for k in ('id', 'url', 'title', 'date', 'passage')} for s in research.get('sources') or []],
            'client_facts': client_facts,
            'assets': [{'src': src, 'alt': meta.get('alt'), 'type': meta.get('type', 'image')} for src, meta in assets.items()][:30],
            'links': [{'url': u, 'title': t} for u, t in links.items() if u != brief['url']],
            'min_words': validate.min_words,
            'words_per_section': round(validate.min_words / 7) + 40,
        }
        writer = self.writer_with_four_attempts(writer)
        # Prompt-only JSON: a strict response schema this large made the mid model loop until the token cap (live run,
        # 2026-11-03). article_validator.ARTICLE_SCHEMA stays as the documented shape; the validator enforces it.
        return writer.write(self.skill, packet, validate, None)
