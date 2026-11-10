"""ArticleQualityJudge: are the new blog articles the content studio wrote worth publishing?

A new article is the longest free text the agent produces (the writer runs at the highest temperature of the whole
pipeline), so it is where invented facts and filler are most likely. The article validator and the fact checker
enforce the rules that can be coded (word counts, every number cited to a dated source). This judge reads the draft
like an editor: does it answer the brief's search intent, is it helpful and specific rather than padded, do its
claims stay within its cited sources, would you put the site's name on it?

Reads (under seo_reports/onpage/articles/, written by seo_optimization/optimization_report_output/onpage_report_writer.py):
    index.json      `articles` [{slug, status, file, markdown, ...}]; only status 'done' has a draft
    <slug>.json     `brief` {primary_keyword, search_intent, format, angle, audience, working_title, questions, url},
                    `article` {title, h1, meta_description, word_count, ...},
                    `fact_check` {verdict, weak_support, sources, freshness}
    <slug>.md       the ready-to-publish draft (the text that is graded)

Evidence (rubric 'article-quality'):
    articles_planned / articles_written
    samples    [{'slug', 'brief': {...}, 'headline': {title, h1, meta_description, word_count},
                 'fact_check': {verdict, weak_support, sources, freshness},
                 'draft_markdown': the draft, cut to the sample budget with a '... [+N chars]' marker}]

Skipped when the content studio wrote no article (it is optional and off when no search data is available).
"""

from seo_agents.agent_evaluation.evaluation_domain_models import EvaluationCategory
from seo_agents.agent_evaluation.llm_judge_evaluators.base_llm_judge_evaluator import BaseLlmJudgeEvaluator
from seo_agents.agent_evaluation.llm_judge_evaluators.evidence_sampling import (as_dict, as_list, compact_fields,
                                                                                evenly_spread_sample, is_safe_file_stem,
                                                                                shorten_text)

ARTICLES_INDEX_FILE = 'onpage/articles/index.json'
ARTICLE_FILE = 'onpage/articles/{}.json'
ARTICLE_MARKDOWN_FILE = 'onpage/articles/{}.md'
STATUS_DONE = 'done'
BRIEF_FIELDS = ('primary_keyword', 'secondary_keywords', 'questions', 'search_intent', 'format', 'angle', 'audience',
                'working_title', 'url')
HEADLINE_FIELDS = ('title', 'h1', 'meta_description', 'word_count')
FACT_CHECK_FIELDS = ('verdict', 'weak_support', 'sources', 'freshness')
DRAFT_SHARE_OF_SAMPLE = 0.7      # the rest of a sample's budget is the brief and the fact check
SHORT_FIELD_CHARS = 240


class ArticleQualityJudge(BaseLlmJudgeEvaluator):
    name = 'article_quality_judge'
    rubric_name = 'article-quality'
    category = EvaluationCategory.OUTPUT_QUALITY
    stage = 'onpage'
    description = 'Are the newly written articles helpful, on-intent for their brief and within their cited sources?'

    def evidence_missing_reason(self, run):
        if not self.written_article_slugs(run):
            return 'the content studio wrote no article (no article with status done in seo_reports/' + ARTICLES_INDEX_FILE + ')'
        return None

    def collect_evidence(self, run):
        slugs = self.written_article_slugs(run)
        samples = [self.sample_of(run, slug) for slug in evenly_spread_sample(slugs, self.sample_size())]
        samples = [sample for sample in samples if sample]
        if not samples:
            return None
        return {'articles_planned': len(self.article_rows(run)), 'articles_written': len(slugs), 'samples': samples}

    # ------------------------------------------------------------------ which articles
    @staticmethod
    def article_rows(run):
        rows = as_list(as_dict(run.read_report_json(ARTICLES_INDEX_FILE)).get('articles'))
        return [row for row in rows if isinstance(row, dict)]

    def written_article_slugs(self, run):
        return [row['slug'] for row in self.article_rows(run)
                if row.get('status') == STATUS_DONE and is_safe_file_stem(row.get('slug'))]

    # ------------------------------------------------------------------ one sample
    def sample_of(self, run, slug):
        """The brief, the fact check and the draft of one article (None when its files cannot be read)."""
        record = as_dict(run.read_report_json(ARTICLE_FILE.format(slug)))
        draft = self.draft_markdown(run, slug)
        if not record or not draft:
            return None
        brief, article, fact_check = (as_dict(record.get(key)) for key in ('brief', 'article', 'fact_check'))
        return {'slug': slug,
                'brief': compact_fields({key: brief.get(key) for key in BRIEF_FIELDS}, SHORT_FIELD_CHARS, 6),
                'headline': {key: article.get(key) for key in HEADLINE_FIELDS},
                'fact_check': compact_fields({key: fact_check.get(key) for key in FACT_CHECK_FIELDS},
                                             SHORT_FIELD_CHARS * 2, 8),
                'draft_markdown': shorten_text(draft, int(self.chars_per_sample() * DRAFT_SHARE_OF_SAMPLE))}

    @staticmethod
    def draft_markdown(run, slug):
        """The text of <slug>.md, or None when it is missing or unreadable."""
        path = run.report_path(ARTICLE_MARKDOWN_FILE.format(slug))
        if path is None or not path.is_file():
            return None
        try:
            return path.read_text(encoding='utf-8')
        except (OSError, UnicodeDecodeError):
            return None
