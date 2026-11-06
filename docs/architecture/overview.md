# Architecture overview

`seo_agents` takes a GitHub website repository, analyses it for SEO inside a Docker sandbox, and opens a pull
request with JSON reports and proposed changes. It never edits the client's source code: every change is a
proposal a human reviews and applies.

What one run produces (all under `<client repo>/seo_reports/`):

| Folder / file | Written by | Contents |
| --- | --- | --- |
| `repo_context.json`, `site_model/`, `exploration/` | `repo_analysis` | Edit-ready model of the site: pages, head tags, links, media, measurements, and where each value lives in the source |
| `keywords/` | `keyword_research` | `keyword_research.csv`, `keyword_map.json` (keyword plan per page), audit files |
| `onpage/` | `onpage` | Per-page change proposals, site-level changes, competitor research, new article drafts |

Related docs: [execution-flow.md](execution-flow.md), [dependency-rules.md](dependency-rules.md),
[ADRs](../decisions/), output contract [`docs/site-model.md`](../site-model.md).

## Package layout

```
src/seo_agents/
  __init__.py        load_dotenv() at import time
  main.py            `seo-agents` CLI (runs on the host)
  orchestrator.py    the 6-step pipeline (runs inside the container)
  sandbox/           Docker sandbox, git clone, PR publisher, container entrypoint, report bundle
  repo_analysis/     step 3: exploration -> seo_reports/ (see its own README.md)
  keyword_research/  step 4: keyword research -> seo_reports/keywords/
  onpage/            step 5: on-page + technical checks, content studio -> seo_reports/onpage/
  site_reports/      shared read side of seo_reports/ (loader, page context, head recipes)
  infrastructure/    adapters for external services: llm/, seo_providers/, typesafe/
  config/            hand-tuned settings: models.py, tool_mapping.py, prompts/, signal_profiles/, env_settings.py,
                     framework_head_recipes.py (framework head-recipe table shared by repo_analysis and site_reports)
  runtime/           step_logger.py (run log), state_reducers.py (LangGraph reducers)
  verification/      precondition checks pulled out of the code that does the work: github_verifier.py (repository
                     URL, commit SHA, branch, login, push branch), environment_verifier.py (required variables,
                     provider credentials, positive-int settings, --env-file entries), input_verifier.py (container
                     entrypoint arguments, bundle, seo_reports folder, repository-relative paths)
  errors/            exceptions.py (ConfigurationError, InvalidInputError, PreconditionError, CommandFailedError),
                     error_codes.py (CLI exit codes), error_handler.py (describe_error, log_failure, attempt,
                     require_success, exit_on_error, reject_input)
```

### Verification, errors and implementation

Functions that do the work call a verifier first and then only execute; they do not format errors themselves.
Full module-by-module audit (what moved, what stays and why): [soc-verification-errors.md](../refactoring/soc-verification-errors.md).

    def main(argv=None):                                   # main.py
        args = parse_args(argv)
        github_url = repository_url(args)
        if not GitHubVerifier().is_valid(github_url):
            return reject_input("not a valid GitHub URL: " + github_url)     # exit code 2
        EnvironmentVerifier().github_token()                                 # ConfigurationError
        pr_url = run_in_sandbox(github_url, args)                            # sandbox always closed

- A verifier returns quietly (or returns the verified value) or raises an `errors/` exception. Each exception
  subclasses the built-in one raised before (`ValueError` or `RuntimeError`), so messages and handlers are unchanged.
- CLI boundaries turn errors into exit codes: `exit_on_error(...)` gives `SystemExit(message)` (exit 1),
  `reject_input(...)` logs and returns `EXIT_INVALID_INPUT` (2).
- Optional work records failures and continues: `attempt(...)` (provider calls), `log_failure(...)` (orchestrator
  steps 4-5). Messages always have the shape `'<label>: <ExceptionType>: <message>'` (`describe_error`).
- Verifier methods take an `error=` type where the caller's established type must not change (for example the
  legacy extractor keeps `ValueError` / `RuntimeError`, because recorded errors show the type name).
- Still inline on purpose: provider protocol errors (`http_cache` HTTP/JSON failures, the `dataforseo` spend cap, the
  `questions` disabled toggle) and plain int parses with no check (`SEO_PR_COMMIT_BUDGET`, skill writer attempts).
- Domain rules stay in their feature: report contracts (`repo_analysis`), LLM answer validators (`onpage/validation`,
  gap workers), keyword gates (`keyword_research/judge`). Adapter-specific errors (`ProviderError`, `JevError`,
  `ModelCallError`) stay next to their adapter.

## Layers

Arrows point from the importer to what it imports. Stages only import upstream stages: `onpage` uses
`keyword_research` contracts and evidence (content studio SERP lookups), `sandbox` uses `repo_analysis` report
constants; `keyword_research` never imports `onpage`. The orchestrator and `sandbox` start the stages. See [dependency-rules.md](dependency-rules.md) for what is enforced.

```mermaid
flowchart TD
    main["main.py (host CLI)"] --> sandbox
    sandbox -- "container_entrypoint analyze" --> orch["orchestrator.py"]
    orch --> repo["repo_analysis"]
    orch --> kw["keyword_research"]
    orch --> onpage["onpage"]
    orch --> sandbox
    kw --> sr["site_reports"]
    onpage --> sr
    repo --> infra["infrastructure (llm, seo_providers, typesafe)"]
    kw --> infra
    onpage --> infra
    infra --> config["config"]
    infra --> runtime["runtime"]
    repo --> config
    kw --> config
    onpage --> config
    sr --> config
    repo --> runtime
    kw --> runtime
    onpage --> runtime
```

`verification` and `errors` sit below everything else (like `config` and `runtime`): every package may import
them, they import only `runtime` (and `verification` imports `errors`). Left out of the diagram to keep it readable.

Data flows between the features only through files in `seo_reports/`: `repo_analysis` writes them,
`site_reports` reads them for `keyword_research` and `onpage`, and `onpage` also reads
`seo_reports/keywords/keyword_map.json`.

## Where each SEO capability lives

Paths are relative to `src/seo_agents/`. Exploration agents collect evidence; on-page checks turn it into proposals.

### On-page (content) checks: `onpage/checks/on_page/`

| Capability | File | Model? |
| --- | --- | --- |
| Search intent, primary query, journey stage | `search_intent_check.py` | yes (small) |
| Keyword placement, stuffing, alignment gaps | `keyword_plan_check.py` | no |
| Page plan: new title, meta description, H1, outline, FAQ | `page_plan_check.py` | yes (mid) |
| Current title / meta description hygiene | `head_hygiene_check.py` | no |
| Heading outline (one H1, no skipped levels) | `heading_structure_check.py` | no |
| Content quality (thin, near-duplicate, readability, placeholder copy) | `content_quality_check.py` | no |
| Image alt text, generic anchors, contextual internal links | `media_links_check.py` | yes (small) |
| Accessible link names, JS-only and broken links | `accessibility_check.py` | no |
| E-E-A-T, AEO/GEO advice | `eeat_advice_check.py` | yes (small, optional) |
| Open Graph / X card tags | `social_meta_check.py` | no |
| Claim verification and freshness | `fact_check_freshness_check.py` | no |

### Technical checks: `onpage/checks/technical/`

| Capability | File |
| --- | --- |
| Canonical, robots meta, lang, viewport, host redirect, soft 404, slug | `technical_check.py` |
| Indexability edge cases (X-Robots-Tag, canonical conflicts, robots.txt, redirect chains) | `indexability_check.py` |
| Crawlability: robots.txt rules, sitemap coverage, crawl errors, 404, pagination | `crawlability_check.py` |
| hreflang and `<html lang>` validity | `hreflang_i18n_check.py` |
| HTTPS, HSTS, security headers, mixed content | `security_check.py` |
| Core Web Vitals, Lighthouse opportunities, compression, caching | `performance_check.py` |
| Structured data (JSON-LD `@id` graph) | `structured_data_check.py` + `onpage/structured_data/` |
| Link hygiene (nofollow, noopener, redirected/insecure hrefs, orphans, depth) | `link_hygiene_check.py` |
| Image technical (width/height, lazy-loading, weight, format) | `media_technical_check.py` |

All technical checks are deterministic. The framework lives in `onpage/checks/`: `base_check.py`
(`OnpageCheck`), `check_helpers.py`, `checklist.py` (`CHECKS` order; each check's `depends_on` gates it per page), and
`qa_consolidation_check.py` (always last: scope gate, dedup, the before/after checklist).

### Other capabilities

| Capability | Location |
| --- | --- |
| Repository exploration (17 deterministic agents) | `repo_analysis/agents/{codebase,crawling_indexing,rendering_performance,security,entity_signals}/`, order in `repo_analysis/repo_analysis.py` (`DETERMINISTIC_AGENTS`) |
| Site model (URL manifest, rendering, attribution, gap workers) | `repo_analysis/site_model/`, `repo_analysis/agents/gap_workers/` |
| Runtime measurement (serve, render, Lighthouse/PageSpeed, link checks) | `repo_analysis/measurement/` |
| Legacy LLM category extractors (deprecated, opt-in) | `repo_analysis/agents/legacy_llm_extractors/` |
| Keyword generation (LLM ideas, business profile) | `keyword_research/generation/` |
| Keyword evidence (provider calls, computed metrics) | `keyword_research/evidence/` (`ProviderResearchToolkit`, `metrics_compute.py`) |
| Keyword judging (gates, Jev questions, scoring) | `keyword_research/judge/` |
| Keyword mapping (cannibalization, clusters) and output | `keyword_research/mapping/`, `keyword_research/output/` |
| Competitor content research (fetch, extract, patterns) | `onpage/content_studio/competitor_*.py`, `html_extractor.py` |
| New article planning, writing, fact check, publishing | `onpage/content_studio/article_*.py`, `content_studio.py` (`ArticleStudio`) |
| Site-level changes (cross-page duplicates, platform changes, robots.txt / sitemap.xml / llms.txt) | `onpage/changes/site_level_builder.py` |
| Output files, on-page PR push | `onpage/output/` |
| Change operations, limits and validators (incl. article limits), model calls | `onpage/changes/`, `onpage/validation/`, `onpage/writer/` |

### Not covered

There is no off-page / backlink capability (no link-building, backlink audit or domain authority data).
Competitor content research is the only competitor feature: it reads the pages that rank for a page's keywords
to compare structure and depth. `KEYWORD_SITE_AUTHORITY` is a manual setting, not measured data.
