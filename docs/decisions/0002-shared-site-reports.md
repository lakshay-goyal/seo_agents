# ADR 0002: Shared `site_reports` package for reading exploration output

Status: accepted (2026-11). Package and class names below are historical: superseded by [ADR 0004](0004-pipeline-aligned-layout.md).

## Context

Both later stages read the exploration output in `seo_reports/`:

- `onpage` needs a per-page context (head tags, headings, copy, links, media, measurements, site URLs).
- `keyword_research` needs the same pages to build a `PageBrief` per page.

The loader (`ExplorationReportsLoader`), the context builder (`PageContextBuilder`) and the head-recipe helpers
lived inside `onpage/` (`onpage/reports/`, `onpage/page_context/`, `onpage/changes/head_recipes.py`).
`keyword_research/page_selection.py` imported them from there, so keyword research depended on on-page internals
even though on-page runs **after** keyword research and consumes its output. A change inside `onpage` could break
keyword research.

## Decision

Create `site_reports/` as the single read side of the exploration output contract:

| Module | Contents |
| --- | --- |
| `exploration_reports.py` | `ExplorationReportsLoader`, `load_reports`, field accessors, `keyword_plan`, `site_origin` |
| `page_context_builder.py` | `PageContextBuilder`, `page_brief` |
| `head_recipes.py` | where title / meta / canonical live for a framework and page |
| `exploration_reports.py` (selection) | `selectable()` (real pages only: no templates, non-page rows, 4xx/5xx), `select_page_ids()` |

Both `keyword_research` and `onpage` import from `site_reports`. `site_reports` imports no feature package.
`keyword_research` must never import `onpage`. Both rules are checked by `tests/test_import_boundaries.py`.
(`head_recipes.py` was later switched to read the framework recipe table from `config/framework_head_recipes.py`,
which `repo_analysis` also uses; it previously lazily imported it from `repo_analysis/tools/routing/head_recipes.py`.)

The functions were moved, not rewritten, so page contexts and page selection behave as before.

## Consequences

- The dependency graph matches the run order: exploration writes files, `site_reports` reads them, the two later
  stages use `site_reports`.
- `onpage` and `keyword_research` select pages with the same rule, because they share `selectable()`.
- Changing the exploration JSON shape now means updating one package (`site_reports`) and its tests.
- `site_reports` is read-only. It must not grow writers or model calls; those belong in a feature package.
