# Web Vitals in the technical SEO pipeline

How this repository measures, diagnoses and tracks page experience, and the concepts behind each piece of code.
Decision record: [ADR 0006](decisions/0006-web-vitals-in-technical-seo.md). Checked against web.dev, Chrome for
Developers (Lighthouse 13, CrUX API / History API) and the Next.js docs on 2026-11-07.

## 1. The concepts, through this code

**Core Web Vitals** are three user-experience metrics Google uses as part of its page experience signals:

| Metric | Measures | Good | Poor | Defined in |
| --- | --- | --- | --- | --- |
| LCP, Largest Contentful Paint | when the biggest text block or image in the viewport is painted (loading) | <= 2.5 s | > 4 s | `shared/config/web_vitals_thresholds.py` |
| INP, Interaction to Next Paint | the slowest tap / click / key-to-next-frame over the visit (responsiveness) | <= 200 ms | > 500 ms | same |
| CLS, Cumulative Layout Shift | how much visible content moves unexpectedly (visual stability) | <= 0.1 | > 0.25 | same |

"Good" is judged on the **75th percentile (p75)** of real visits, separately for phones and desktops. FID was replaced
by INP in March 2024; `classify_metric_value('fid_ms', ...)` returns None on purpose.

**How they relate to SEO.** Google's ranking systems use page experience signals, but relevance dominates: good
vitals do not make a page rank, poor vitals rarely sink a highly relevant page. Treat them as a user-experience quality
bar and a tie-breaker, never as a ranking guarantee. That is why the check's findings are advice, not "SEO errors".

**Supporting metrics** explain a slow LCP: TTFB (server answer, good <= 800 ms) and FCP (first paint, good <= 1.8 s).
**Lab diagnostics** exist only in Lighthouse: TBT (main-thread blocking between FCP and interactive) and Speed Index.
TBT correlates with INP but is not INP: a lab page load has no user interactions. The Lighthouse performance **score**
is a weighted lab score - a 100 does not mean real users pass Core Web Vitals.

**Field vs lab data.**

| Kind (`data_kind`) | Where it comes from | Use it for | Code |
| --- | --- | --- | --- |
| `field-url` | CrUX API, p75 of real Chrome users on this URL, rolling 28 days | the Core Web Vitals assessment | `chrome_ux_report_client.py` |
| `field-origin` | CrUX for the whole origin when the URL has too few visits | a site-wide signal, labelled "origin-wide" | same |
| `lab` | Lighthouse: N page loads on an emulated slow phone / desktop, median per metric | diagnosis, budgets, before/after | `lighthouse_audit.py` |
| `browser-observed-lab` | one headless Chromium load per device on every rendered page | which element shifted, which script blocked | `browser_web_vitals_probe.py` |
| `synthetic-interaction` | a scripted click on a menu/accordion (mobile at 4x CPU slowdown) | locating slow event handlers | same |

Field data moves slowly: a fix deployed today changes the 28-day p75 gradually over four weeks. Lab data reacts
immediately but describes one emulated device on one network. They disagree routinely; both are reported, never
averaged into one score (`performance_check.metric_observations` keeps the kind on every value).

**How LCP is found and prioritised (and why it is slow).** The browser can only download the LCP image once it has
discovered it. web.dev splits LCP into four phases, read by `lighthouse_report_parsing.lcp_element_and_breakdown` and
judged by `web_vitals_diagnosis.diagnose_lcp`:

1. *time to first byte* - HTML arrives late -> server work, redirects, missing edge caching
2. *resource load delay* - the image is discovered late -> not in the initial HTML (CSS background, inserted by JS),
   `loading="lazy"`, or no `fetchpriority="high"` (Lighthouse's `lcp-discovery` checklist)
3. *resource load duration* - the image is heavy -> format (AVIF/WebP), size (srcset/sizes), compression
4. *element render delay* - downloaded but not painted -> render-blocking CSS/JS, long tasks, client-side rendering

Certain facts (lazy-loaded, not discoverable) are listed before the proportional phase split. Gotcha learnt on the
fixture run (section 4): Lighthouse simulates a slow 4G phone but takes phase *times* from the unthrottled trace, so
on a local server download time looks like zero. `simulated_download_ms` converts the LCP request's bytes to a
download time on the simulated network so a 1 MB hero is still blamed correctly.

**How JavaScript hurts responsiveness (INP).** The browser runs your JavaScript, layout and painting on one main
thread. An interaction's latency = *input delay* (thread busy with other tasks when the user tapped) + *processing*
(the event handlers) + *presentation delay* (style, layout and paint of the next frame). The probe records each phase
from Event Timing entries and the scripts inside long animation frames (`invoker` such as `BUTTON#menu.onclick`).
Fixes per phase are in `INTERACTION_PHASE_FIX`: yield in long tasks, keep handlers small, shrink the DOM update.

**What causes layout shifts.** Content moves when its space is not reserved before it loads: images/iframes without
`width`/`height`, banners or ads inserted above content, web fonts swapping in with different metrics, animations of
`top`/`height`. Shifts within 500 ms of a user input are expected and excluded. CLS is the largest *session window*
(shifts < 1 s apart, window <= 5 s). `diagnose_cls` maps each cause (Lighthouse `cls-culprits`, browser `sources`)
to its fix. Never "fix" CLS by hiding content.

**Network waterfalls.** Each request that is only discovered after another one finishes adds a round trip: HTML ->
CSS -> font, or HTML -> JS bundle -> API call -> image. Lighthouse's `network-dependency-tree` / `critical-request-chains`
show the chain (`performance.network_dependency_chain`); `preconnect`, preload of the true LCP resource and server
rendering shorten it.

**Frontend architecture.** Server-rendered or statically generated pages put content (and the LCP element) in the
first HTML; client-rendered SPAs paint it only after the bundle downloads and runs. `framework_hint` gives the
detected framework's own feature (Next.js 16 `<Image preload>` - `priority` before 16 -, `next/font`, `next/script`;
Nuxt `<NuxtImg preload>`; Astro `client:visible`; Angular `NgOptimizedImage priority`, `@defer`; SPAs: pre-render).
Rules of one framework are never applied to another.

## 2. Data flow

```
step 3 codebase_exploration                                         step 5 seo_optimization
  MeasurePageStage  -> page_renderer + browser_web_vitals_probe  ->  page['runtime_performance'] ----+
  AttributionStage  -> resolve_field_origin, run_lighthouse        ->  page['performance'] {mobile, desktop,
                       (lighthouse_audit: CLI median / PSI + CrUX)       field_data}                    |
  AssembleStage     -> attach_web_vitals_analysis: budgets,         ->  performance.json               |
                       comparison vs performance_history.json           performance_history.json      |
                                                                    PageContextBuilder ctx -----------+
                                                                    -> PerformanceCheck (check 19) + MediaTechnicalCheck
                                                                    -> seo_reports/onpage/ proposals (human-approved)
```

`issue_ranking._performance_issues` adds `cwv_lcp` / `cwv_inp` / `cwv_cls`, `performance_regression` and
`performance_budget_exceeded` to the planner summary. The PR always commits `performance_history.json`.

## 3. What existed and what was wrong (audit, 2026-11-07)

| Capability | Before | Problem | Action |
| --- | --- | --- | --- |
| Lighthouse lab metrics | CLI or PSI, 3 runs | "median" = run nearest median LCP; other metrics from that run | median per metric, run values kept (`median_lab_result`) |
| LCP element / opportunities | `largest-contentful-paint-element`, `details.type == 'opportunity'` | removed in Lighthouse 13 (installed by default): silently empty | `lighthouse_report_parsing.py` reads 12 + 13 by topic |
| Lighthouse install | `npm i -g lighthouse` (13) | 13 needs Node >= 22.19, sandbox has 20 | 13 on Node >= 22.19, else 12 |
| Field data | CrUX PHONE only, only for public measured URLs, errors swallowed; PSI CrUX block | never ran for sandbox-served sites; PSI CrUX being removed | CrUX client, both devices, production origin, error reasons, history API |
| INP | `inp_ms` from a lab audit that does not exist in navigation runs | lab "INP" impossible | field only; TBT + synthetic interactions labelled as diagnostics |
| Devices | mobile else desktop | desktop never judged | both judged, one finding lists failing devices |
| Assessment | none | - | `core_web_vitals_assessment` (field only) |
| Root causes | generic text per metric | no evidence-based diagnosis | `web_vitals_diagnosis.py` |
| CLS / LCP on unmeasured pages | none (Lighthouse runs on one page per template) | most pages blind | browser probe on every rendered page |
| Budgets, regressions, history | none | no before/after evidence | budgets, `performance_history.json`, noise-aware verdicts |
| Search Console CWV | none | no public API for that report | documented, not called |
| RUM | none | needs consent + deploy rights | recommended (opt-in) when no field data |
| Lazy LCP image below the desktop fold | no change (fold judged on desktop render) | found on the fixture run | eager + fetchpriority change when measured as LCP |
| Lighthouse URL | route URL (`/menu`) | 404 when the crawler had loaded `/menu.html` | the page's measured final URL |

## 4. A worked example (real measurements)

A static fixture page (4.3 MB lazy, unsized hero PNG; render-blocking CSS + JS; 600 ms synchronous script; a banner
inserted above content after 800 ms) was explored three times with Lighthouse 13.6.0 (3 runs/device), applying the
proposals in between, exactly as a reviewer would:

| Run | Change applied | Mobile LCP | Mobile TBT | CLS | Desktop LCP | Verdict (next run) |
| --- | --- | --- | --- | --- | --- | --- |
| 1 | - | 3.31 s | 0 ms | 0.163 | 3.96 s (runs 3.96 / 0.87 / 3.96: `exceeded-noisy`) | - |
| 2 | hero eager + sized + 800 px, banner slot reserved, JS deferred and chunked (20 ms), CSS inlined, thumb lazy | 8.25 s | 845 ms | 0.025 | 1.24 s | **mixed**: CLS, FCP improved; LCP, TBT regressed |
| 3 | thumb (the measured mobile LCP!) eager, images compressed, 5 ms chunks | 2.25 s | 0 ms | 0.025 | 0.49 s | **improved**, all budgets within |

Lessons the data taught: lazy-loading an image that is the *mobile* LCP made LCP worse; 20 ms chunks become 80 ms
long tasks under Lighthouse's 4x CPU slowdown; a single desktop run of 0.87 s among two of 3.96 s is noise, which is
why budgets and verdicts look at every run. No field data existed (local fixture, no CrUX key), and the report said so.

## 5. Running it

```bash
# local checkout, served site, Lighthouse on PATH (npm i -g lighthouse@13 on Node >= 22.19)
SEO_LIGHTHOUSE=1 python -m seo_agents.codebase_exploration <checkout> --site-url http://127.0.0.1:3000 --render
# field data for the production site
CRUX_API_KEY=... SEO_WEB_VITALS_FIELD_ORIGIN=https://www.example.com SEO_LIGHTHOUSE=1 python -m seo_agents.codebase_exploration ...
# then the checks (needs OPENROUTER_API_KEY for the content checks of step 5)
python -m seo_agents.seo_optimization <checkout>/seo_reports
# full pipeline in the sandbox (Lighthouse + Playwright are provisioned with SEO_RENDER=1 or SEO_BUILD=1)
seo-agents https://github.com/<owner>/<repo> --render   # or SEO_RENDER=1
```

| Setting | Effect | Needs |
| --- | --- | --- |
| `SEO_LIGHTHOUSE` | `auto` (`utils/config.py`) / `1` = on, `0` off, `npx`; an empty override (`SEO_LIGHTHOUSE=`) = off | Node + Chromium |
| `SEO_LIGHTHOUSE_RUNS` / `_MAX_PAGES` / `_CONCURRENCY` | runs per device (median), representative pages, parallel pages | - |
| `PAGESPEED_API_KEY` | lab via PageSpeed Insights when the CLI is missing (public URLs only) | Google Cloud key |
| `CRUX_API_KEY` | field data (falls back to `PAGESPEED_API_KEY`) | Google Cloud key with the Chrome UX Report API enabled |
| `SEO_WEB_VITALS_FIELD_ORIGIN` | the production origin for CrUX when the measured site is local | - |
| `SEO_WEB_VITALS_HISTORY=0` | skip the CrUX History API trend | - |
| `SEO_WEB_VITALS_BUDGETS` | JSON file or inline JSON merged with the default budgets | - |
| `SEO_WEB_VITALS_PROBE=0` / `SEO_WEB_VITALS_INTERACTIONS=0` | disable the browser probe / its synthetic clicks | Playwright |

## 6. Reading the reports

- `seo_reports/exploration/performance.json` - `routes.<id>.mobile|desktop` (lab: `metrics` medians, `metric_runs`,
  `lcp_element`, `lcp_breakdown`, `lcp_discovery`, `layout_shift_culprits`, `long_tasks`, `opportunities` by `topic`),
  `routes.<id>.field_data` (CrUX per device: `scope`, `collection_period`, p75 + `category` + `distribution`,
  `assessment`), `budget`, `comparison`; `runtime.<id>` (browser probe); `site` (field origin and how it was chosen,
  CrUX history, budgets used, totals).
- `seo_reports/exploration/performance_history.json` - one entry per run; `snapshot_sha256` changes when the code
  changed. Same hash + different numbers = environment noise, not your code.
- `seo_reports/onpage/` - check 19 advice: `evidence.by_device.<device>.data_kind` says which kind of data the
  finding rests on; `evidence.root_causes` lists causes, or says none was identified.
- Comparison verdicts: `regressed` / `improved` need a change larger than max(noise floor, 10 %) **and** non-overlapping
  run ranges; `possible-*` means re-measure; `mixed` means one metric was traded for another. `field_trend` is a
  28-day rolling signal and never confirms a single change.

## 7. Safety boundaries

- Only proposals are produced; the human applies approved changes (step 5 never edits client code).
- Synthetic clicks touch disclosure widgets only (`[aria-expanded]`, `summary`, `[aria-haspopup]`) outside forms and
  links, skip labels like delete / pay / submit / log out, and stop if the URL changes. Authenticated pages are not
  logged into.
- No analytics or RUM is ever injected; RUM is a recommendation with consent, sampling and no personal data.

## 8. Limitations

- INP needs real interactions: without CrUX data there is no INP value, only diagnostics.
- CrUX covers Chrome users with enough traffic; small or new sites get "no data" (reported, not hidden).
- Lighthouse runs on one representative page per template (`SEO_LIGHTHOUSE_MAX_PAGES`); other pages have the
  browser probe only (unthrottled network, so its LCP is optimistic).
- Lab numbers vary by machine; compare runs from the same environment (the sandbox) only.
- Search Console's Core Web Vitals report has no API. PageSpeed Insights' own CrUX block is not used.
- Framework hints cover Next.js, Nuxt, Astro, SvelteKit, Gatsby, Angular and client-rendered SPAs.
