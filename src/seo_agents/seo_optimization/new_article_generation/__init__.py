"""New blog articles researched against the competitors that rank (seo_reports/onpage/articles/).

Files, in reading order:
    article_generation_pipeline.py  ArticleGenerationPipeline: plan -> write -> fact-check -> render (the 'articles' node)
    competitor_research.py          CompetitorResearch: which pages rank, what they contain (the 'competitors' node)
    serp_source.py                  SerpSource: top organic results + People Also Ask for a keyword
    duckduckgo_web_search.py        DuckDuckGoWebSearch: keyless fallback when no SERP provider is configured
    competitor_fetcher.py           CompetitorFetcher: robots-aware, cached GET of one competitor page
    html_content_extractor.py       HtmlContentExtractor: fetched HTML -> compact analysable record
    competitor_pattern_analyzer.py  CompetitorPatternAnalyzer: patterns competitor pages share
    article_planner.py              ArticlePlanner: which articles to write (model)
    article_writer.py               ArticleWriter: one article from a brief + research (model)
    article_validator.py            ArticleValidator: the article answer against the content rules (one method per block tag)
    article_rules.py                ArticleRules: deterministic rules every article must pass
    article_fact_checker.py         ArticleFactChecker: fact-check and freshness report
    article_renderer.py             ArticleRenderer: Markdown + JSON-LD
    article_publisher.py            ArticlePublisher: opt-in, human-run apply step into a static-Markdown blog
    article_placeholder_illustration_renderer.py
                                    placeholder_illustration_svg(): the SVG card article_publisher draws for an
                                    image the app does not have yet
"""
