# seo_optimization: step 5 of the pipeline

Turns the exploration output into concrete, reviewable SEO change proposals for every selected page:
"this is the page today, this is what it should be, and why".

```
python -m seo_agents.seo_optimization <seo_reports dir> [--site-url URL] [--pages ID|URL ...] [--run-date YYYY-MM-DD] [--publish]
```

## What it reads

- `seo_reports/site_model/` and `seo_reports/exploration/` written by step 3 (`codebase_exploration/`), read through
  `exploration_report_reader/` (`ExplorationReportsLoader` + `PageContextBuilder`).
- `seo_reports/keywords/keyword_map.json` from step 4 (`keyword_research/`), when it exists. Without it the
  search-intent check proposes its own keyword hypotheses.
- The live web, only for competitor research (pages that rank for the page's keywords). It never reads or edits
  the client's source code.

## Run order (`seo_optimization_workflow.py`, `SeoOptimizationWorkflow`)

1. `load`: one page context per selected page (`SEO_ONPAGE_MAX_PAGES`).
2. `competitors`: competitor research per page (`new_article_generation/competitor_research.py`).
3. The 21 checks, one LangGraph node each, in `CHECK_RUN_ORDER` (`seo_check_framework/seo_check_factory.py`).
   Pages run in parallel inside a check. A check whose `depends_on` checks failed is skipped for that page.
4. `site`: site-wide changes (`SiteWideChangeBuilder`).
5. `articles`: new blog articles (`ArticleGenerationPipeline`, `SEO_ONPAGE_ARTICLES`, 0 = off).
6. `write`: `OnpageReportWriter` writes `seo_reports/onpage/`.

## The 21 checks by category

`SeoCheckFactory` builds every check. Each check's `seo_category` says which group it belongs to. The `name` (in
quotes below) is the result key in the output JSON, so it never changes when a class is renamed.

| # | name | class | category |
|---|------|-------|----------|
| 1 | `intent` | SearchIntentCheck (model) | on-page |
| 2 | `keyword_plan` | KeywordPlacementCheck | on-page |
| 3 | `page_plan` | PagePlanCheck (model) | on-page |
| 4 | `media_links` | ImageAltAndInternalLinksCheck (model) | on-page |
| 5 | `advice` | EeatAdviceCheck (model, optional) | on-page |
| 6 | `media_technical` | MediaTechnicalCheck | technical |
| 7 | `accessibility` | LinkAccessibilityCheck | on-page |
| 8 | `technical` | PageTechnicalBasicsCheck | technical |
| 9 | `structured_data` | StructuredDataCheck | technical |
| 10 | `social_meta` | SocialMetaCheck | on-page |
| 11 | `fact_check` | FactCheckFreshnessCheck | quality assurance |
| 12 | `head_hygiene` | HeadHygieneCheck | on-page |
| 13 | `heading_structure` | HeadingStructureCheck | on-page |
| 14 | `content_quality` | ContentQualityCheck | on-page |
| 15 | `link_hygiene` | LinkHygieneCheck | technical |
| 16 | `indexability` | IndexabilityCheck | technical |
| 17 | `hreflang_i18n` | HreflangI18nCheck | technical |
| 18 | `security` | SecurityCheck | technical |
| 19 | `performance` | PerformanceCheck | technical |
| 20 | `crawlability` | CrawlabilityCheck | technical |
| 21 | `qa` | QaConsolidationCheck (always last) | quality assurance |

- On-page: the content and HTML a writer edits (title, headings, copy, links, images, social tags).
- Technical: how search engines fetch, render, index and trust the page (canonical, robots, JSON-LD, HTTPS, speed).
- Quality assurance: checks of the proposals themselves. `fact_check` verifies claims written by the model checks
  and returns a verdict per change. `qa` hands every check's proposals and those verdicts to `PageChangeProposals`,
  which gates scope, removes duplicates across all checks and builds the before/after checklist.

There is no off-page check here. Off-page signals (brand/entity mentions, local business presence, shareable link
assets) are only collected during exploration (`codebase_exploration/seo_signal_collectors/off_page_seo_signals/`).
This stage does not propose off-page work such as link building.

## Folders

- `seo_check_framework/`: `BaseSeoCheck` and `check_result()` (the result shape), `SeoCheckFactory` (registry and run
  order), `PageContext` (one page's facts + earlier check results, and the questions every check asks about them).
- `on_page_seo_checks/`: the 10 on-page checks.
- `technical_seo_checks/`: the 9 technical checks.
- `quality_assurance_checks/`: the fact check and the final consolidation check.
- `change_proposals/`: `PageChangeProposals` (a change's whole life: first status, fact-check verdicts, scope gate,
  dedup, default view, before/after checklist, cross-page duplicates; the only place `status` changes), the change
  field table (`change_field_meanings.py`), edit targets (`change_operations.py`), the expected-page HTML preview and
  site-wide changes.
- `content_validation/`: numeric limits (`content_policy.PAGE_CONTENT_LIMITS`) and validators that every generated text must pass,
  one module per concern (tokenisation, answer shape, number grounding, keyword density / coverage, links, content blocks)
  behind the `ContentValidators` Tool wrapper.
- `json_ld_structured_data/`: visible page facts (`visible_page_facts/`, one module per fact family), then JSON-LD
  nodes, then strict validation (`json_ld_validation_rules.py` runs the shared property checks, then one rule class
  per schema.org @type family from `JsonLdTypeRuleRegistry` in `json_ld_type_rules.py`).
- `llm_content_writer/`: `ContentWriter`. It runs the skill prompt, the model, the validator and the repair loop.
  Prompts live in `shared/config/prompts/onpage/<skill>/SKILL.md`.
- `new_article_generation/`: competitor research (SERP, fetch, extract, analyze) and the new-article pipeline.
- `optimization_report_output/`: `OnpageReportWriter` and `OnpageReportsGitPublisher` (`--publish`).

## What it writes (`seo_reports/onpage/`)

`index.json` (run metadata and the checklist), `site.json` (site-wide changes), `client_inputs.json` (facts only the
owner can supply), `pages/<id>.json` plus `pages/<id>.expected.html` (per-page changes and preview),
`competitors/index.json`, `articles/` (index, `<slug>.json`, `<slug>.md`) and a `README.md` for reviewers.
