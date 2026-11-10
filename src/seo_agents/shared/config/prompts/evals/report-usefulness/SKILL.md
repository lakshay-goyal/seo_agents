---
name: report-usefulness
description: Grades whether the reports of all stages, read together as the site owner reads them, are clear, prioritised, actionable and consistent with each other.
kind: llm_judge
---
## What you grade
The deliverable as a whole. The site owner receives a pull request with the keyword research, the on-page proposals
and the off-page plan. You see a slice of all three side by side. Would this help the owner improve their SEO, and
do the parts agree?

## Evidence fields
- `reports_present`: which stages wrote a report (`keywords`, `onpage`, `offpage`). `pipeline_errors`: stages that
  failed, as the pipeline recorded them.
- `keyword_research`: summary of the keyword stage (pages complete, partial and failed, candidates, final status
  counts, `degraded` = no keyword data provider was configured, `warnings`).
- `onpage_site_wide`: the first site-wide changes (platform, redirects, robots, sitemap) and `apply_order`.
- `offpage`: summary of the off-page stage (counts by type, action and risk, `top_opportunities`,
  `unavailable_sources`, `warnings`, `errors`, `approval_required`).
- `samples`: one per sampled page, the SAME page as two stages see it:
  - `keyword_plan` (from the keyword stage): `primary`, `intent`, `secondary`, `questions`, `status`.
  - `onpage` (from the on-page stage): `primary_query`, `query_source` (`keyword-research` = the on-page stage used the
    keyword plan; `model-hypothesis` = it guessed the query itself), `quality_verdict`, `quality_reasons`,
    `counts`, `first_changes` (field, op, status, impact, value, rationale).
  Either may be null when that stage did not report on the page.

## What to check
- Actionable: the owner can tell what to do. Changes carry exact values, opportunities carry a next step. A report
  that only lists observations is not actionable.
- Prioritised: it is clear what to do first (`apply_order`, impact, priority) and the order makes sense: changes
  that unblock others come first; high impact is not buried under trivia.
- Clear: an owner who is not an SEO specialist could follow it. Internal jargon and unexplained ids are defects
  when they hide the meaning.
- Consistent across stages. This is the check only you can make:
  - For a page with both views: does `onpage.primary_query` match `keyword_plan.primary` (or a close variant)? When
    keyword research exists for the page but `query_source` is `model-hypothesis`, the on-page stage ignored it.
  - Do the first on-page changes of a page actually serve its primary keyword?
  - Does the off-page plan point to pages and topics the other stages treat as important?
  - Do two reports state contradictory facts about the site (brand name, site type)?
- Honest about gaps: a missing stage (`reports_present` false, an entry in `pipeline_errors`), degraded data or
  unavailable sources must be visible to the owner. A complete-looking deliverable that hides a failed stage is
  worse than an incomplete one that says so.
- Proportion: a handful of valuable changes beats hundreds of low-value ones.

## Scale
- 5: clear, prioritised, concrete, the stages agree, and gaps are stated. The owner could act on it today.
- 4: useful and consistent; minor issues (some jargon, priorities slightly off, one page with thin proposals).
- 3: useful in parts, but one stage is missing or thin, or there is one real contradiction between stages, or
  the owner would struggle to see what to do first.
- 2: hard to act on: stages contradict each other on several pages, or most content is generic, or a failed stage
  is not acknowledged.
- 1: misleading or unusable: contradictory throughout, mostly empty, or presenting failed work as done.

## Common failures
- Judging one stage in depth and forgetting the cross-stage comparison.
- Treating a null `keyword_plan` or `onpage` on some sampled pages as a contradiction (stages may select
  different pages); it is a coverage gap, and only a problem when widespread.
- Penalising an optional stage that was skipped for a stated reason as if it had failed silently.
