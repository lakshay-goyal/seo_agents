# ADR 0006: Web Vitals inside the existing technical SEO path, field data first, fixes validated on the next run

Status: accepted (2026-11-07).

## Context

Web Vitals support already existed: `live_site_measurement/lighthouse_audit.py` (Lighthouse CLI / PageSpeed Insights
/ CrUX), `technical_seo_checks/performance_check.py` (check 19) and `media_technical_check.py` (image LCP / CLS
changes), plus the `performance_web_vitals` source collector. An audit (docs/web-vitals.md, "What existed and what was
wrong") found it partly broken and partly incomplete:

- The sandbox installs the latest Lighthouse, which is 13 since October 2025. Lighthouse 13 removed
  `largest-contentful-paint-element`, `render-blocking-resources`, `prioritize-lcp-image`, `uses-long-cache-ttl` and
  others in favour of "insight" audits, so the LCP element and almost every opportunity were silently empty.
  Lighthouse 13 also needs Node >= 22.19 while the sandbox's Debian nodejs is 20.
- CrUX was queried for phones only, only when the measured URL was public (never, for a site served inside the
  sandbox) and every error was swallowed. PSI's CrUX block was used although Google is removing it from that API.
- The check judged one device (mobile, falling back to desktop), mixed field and lab values without saying which, and
  could report "INP" from a lab run (Lighthouse navigation runs have no interactions).
- No root-cause analysis (LCP phases, CLS culprits, interaction phases), no budgets, no comparison between runs.
- Lighthouse "median" was the run closest to the median LCP; other metrics came from that one run.

## Decisions

1. **No new stage, agent or workflow engine.** Measurement stays in step 3 (`codebase_exploration`), judgement stays
   in check 19 inside `SeoOptimizationWorkflow` (so QA consolidation still dedups across all checks). New code follows
   the layer rules: API clients in `external_service_clients/web_performance_apis/`, metric definitions in
   `shared/config/`, pure diagnosis helpers next to the check.
2. **One table of metric definitions** (`shared/config/web_vitals_thresholds.py`): thresholds, unit, kind
   (core / supporting / lab diagnostic) and each source's metric name. A standards change is a one-row change.
3. **Data kinds are never blended.** Every value carries `data_kind` (`field-url`, `field-origin`, `lab`,
   `browser-observed-lab`, `synthetic-interaction`). The Core Web Vitals assessment uses field p75 only. INP is only
   reported from field data; TBT and synthetic clicks are labelled as diagnostics, not INP.
4. **Field data from the CrUX API**, for the page's public production URL (`SEO_WEB_VITALS_FIELD_ORIGIN`, the served
   URL when public, else hosts declared in the source, verified against CrUX). URL scope first, origin scope as a
   labelled fallback. CrUX History API for the origin's weekly trend. PSI is lab-only.
5. **Lighthouse 12 and 13 are both parsed** into topics; the provisioner installs 13 on Node >= 22.19, else 12.
   Every lab metric is the median of N runs and the run values are kept.
6. **A browser probe on every rendered page** (PerformanceObserver in the existing Playwright render): LCP element,
   layout-shift sources, long animation frames and safe synthetic clicks on disclosure widgets only. Lighthouse runs on
   one page per template; the probe covers the rest.
7. **Fixes stay human-approved.** The pipeline never edits client code (ADR 0002/0004 and the on-page design), so
   "apply then re-measure" is split across runs: each run appends to `seo_reports/exploration/performance_history.json`
   (always committed, like the off-page ledger) and the next run compares page by page with noise-aware verdicts.
   Budgets (`SEO_WEB_VITALS_BUDGETS`, defaults are starting points) separate "exceeded in every run" from "noisy".
8. **No RUM injection.** Adding analytics to someone's site needs consent and deployment rights; the check recommends
   the `web-vitals` library (opt-in, sampled, no personal data) when no field data exists.
9. **Search Console** has no public API for its Core Web Vitals report; it is documented, not called.

## Consequences

- performance.json gains `field_data` per device, `budget`, `comparison`, `runtime` and a `site` block; finding topics
  are Lighthouse-version independent (`performance.render_blocking`, not `performance.render-blocking-resources`).
- A mobile LCP image found by measurement now gets an eager/priority change even when it is below the desktop fold.
- The first run has no comparison; before/after evidence starts with the second run on the same repository.
- CrUX needs a Google Cloud API key and enough real traffic; small sites get an explicit "no field data" finding.
