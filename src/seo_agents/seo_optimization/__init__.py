"""Step 5 of the pipeline: on-page, technical and quality-assurance SEO proposals for every selected page.

Reads only the exploration JSON in seo_reports/ (and the optional keywords/keyword_map.json from step 4) and writes
current-vs-expected change proposals to seo_reports/onpage/. Never reads or edits the client source. See README.md.

Files and folders, in reading order:
    seo_optimization_workflow.py   SeoOptimizationWorkflow: load -> competitors -> 21 checks -> site -> articles -> write;
                                   the graph nodes and SeoOptimizationNodeFactory (builds them in graph order)
    __main__.py                    CLI: python -m seo_agents.seo_optimization <seo_reports dir>
    seo_check_framework/           BaseSeoCheck, SeoCheckFactory (registry + run order), result helpers
    on_page_seo_checks/            checks of the content and HTML a writer edits (intent, keywords, headings, ...)
    technical_seo_checks/          checks of crawling, indexing, rendering, security and performance
    quality_assurance_checks/      checks of the generated proposals (fact check, final consolidation)
    change_proposals/              change operations, the expected-page preview, site-wide changes
    content_validation/            content limits/policy and the validators model output must pass
    json_ld_structured_data/       visible page facts -> JSON-LD nodes -> validation rules
    llm_content_writer/            ContentWriter: the skill-guided model writer used by model checks
    new_article_generation/        ArticleGenerationPipeline: competitor research + new blog articles
    optimization_report_output/    OnpageReportWriter (seo_reports/onpage/) and OnpageReportsGitPublisher
"""

from seo_agents.seo_optimization.seo_optimization_workflow import SeoOptimizationWorkflow, build_seo_optimization_graph, run_seo_optimization

__all__ = ['SeoOptimizationWorkflow', 'build_seo_optimization_graph', 'run_seo_optimization']
