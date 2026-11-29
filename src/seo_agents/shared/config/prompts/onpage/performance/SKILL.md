---
name: performance
description: Core Web Vitals per device with the data kind always stated (CrUX field p75 > Lighthouse lab median > browser probe), root causes (LCP phases and discovery, CLS culprits, interaction phases), Lighthouse 12/13 audits by topic, budgets, regressions against the previous run, compression, caching, server response, fonts and JS-only rendering. Deterministic.
kind: deterministic
order: 19
---
## Checks (`seo_optimization.technical_seo_checks.performance_check.check_performance`)
Thresholds come from `shared/config/web_vitals_thresholds.py` (LCP 2500/4000 ms, INP 200/500 ms, CLS 0.1/0.25,
FCP 1800/3000 ms, TTFB 800/1800 ms; TBT 200/600 ms lab only). "good" is inclusive.
Mobile and desktop are judged separately; one finding per metric lists every failing device.
Evidence order per metric: CrUX URL p75 (`field-url`) > CrUX origin p75 (`field-origin`, labelled origin-wide and one
impact level lower) > Lighthouse median of N runs (`lab`). INP is only reported from field data; TBT is labelled
"lab proxy for responsiveness, not INP"; a synthetic click is labelled "not INP".
Root causes come from `web_vitals_diagnosis.py`; when the evidence supports none, the finding says so.
`media_technical` owns image changes (width/height, lazy-loading, fetchpriority, image weight); this check names the
LCP element and cause but never repeats those changes or Lighthouse's image-delivery audit.

| Check | Pass condition | Output |
| --- | --- | --- |
| LCP / CLS / INP | p75 (field) or lab median <= good line on every device | advice (high when poor on field data) with `root_causes` |
| FCP / TTFB / TBT | <= good line | advice (supporting / lab-diagnostic: lower impact) |
| Lighthouse topics | no failing audit for render_blocking, unused_javascript, unused_css, unminified_*, redirects, legacy_javascript, duplicated_javascript, network_dependency_chain, third_parties, dom_size, forced_reflow, non_composited_animations, modern_http, viewport | advice per topic with savings (framework hint when known) |
| main thread | no Lighthouse long task / browser long animation frame > 50 ms with an attributable script | advice `performance.main_thread` |
| synthetic interaction | slowest disclosure-widget click <= 200 ms (mobile at 4x CPU slowdown) | advice `performance.interaction_latency` with the dominant phase |
| budgets | no budget exceeded in every run (`SEO_WEB_VITALS_BUDGETS`, defaults in `shared/config/performance_budgets.py`) | advice `performance.budget` (noisy overruns only listed) |
| regression | no metric worse than the previous run beyond the noise floor with non-overlapping runs | advice high `performance.regression` (says when the change was mixed) |
| field data | CrUX answered for this site | advice low `performance.field_data`, once per site |
| compression | no Lighthouse `uses-text-compression` / document-latency `uses_compression: false` (any device) | site change `platform.compression` (`chg_compression`); advice low on a local origin |
| caching | HTML has Cache-Control without no-store; static assets have long lifetimes (Lighthouse cache audit) | advice low / medium |
| server response | headers within 800 ms (probe timing; skipped when the page fetch was redirected) | advice |
| font-display | no `no-font-display` site gap and no failing font-display audit | advice low (site-wide, once) |
| JS dependency | title and links exist without JavaScript | advice high |
