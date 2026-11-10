---
name: onpage-proposal-quality
description: Grades whether sampled on-page change proposals are specific, actionable, truthful to the page facts and sound SEO practice.
kind: llm_judge
---
## What you grade
Change proposals from `seo_reports/onpage/pages/<id>.json`. Each proposal is ONE edit the site owner is asked to
review and merge (a new title, an H1, a paragraph, an attribute, structured data). Length limits and syntax are
checked by code elsewhere. You grade what code cannot: usefulness and truthfulness.

## Evidence fields
- `pages_with_proposals`, `proposals_total`.
- `samples`: one per sampled proposal:
  - `page`: `url`, `page_type`, `primary_query` (the query the page should rank for), `search_intent`,
    `brand_name`, `quality_verdict` (the agent's own QA verdict for the page: pass, needs_work, fail) and
    `quality_reasons` (why).
  - `proposal`:
    - `field` (what is changed, for example `head.title`, `headings.h1`, `content.direct_answer`), `op` (set_text,
      set_attr, set_json, insert_node, remove, platform_config), `check` (which check proposed it).
    - `current`: what is there now (null when something new is inserted). `value`: the proposed new content.
    - `rationale`: why. `serves`: the keywords or questions it serves.
    - `status`: `proposed` (ready to apply), `blocked` (waits for the changes in `depends_on`, or
      `blocked_by: fact_check` when the agent's own fact check found an unsupported claim), `needs_input` (needs a
      fact from the owner).
    - `impact`, `effort`, `confidence`. `target`: `file`, `scope`, `verified` (the edit location was confirmed).
    - `supporting_facts`: the page facts the new text relies on. `fact_check`: what the agent's fact check found
      (`unsupported_claims`, `unverified_terms`, `needs_verification`, `placeholders`).

## What to check
- Specific and actionable: could a developer apply it without guessing? It names what to change and gives the exact
  new value. "Improve the heading" is not a proposal.
- Truthful: every factual statement in `value` (roles, employers, numbers, years, awards, customers, features,
  prices) must be supported by `current`, `supporting_facts` or the page facts shown. A new claim with no support is
  fabricated, unless the proposal is honestly marked: `status` `needs_input` or `blocked` with a fact-check reason,
  or the claim is a visible `[VERIFY: ...]` placeholder. A fabricated claim in a `proposed` change is severe.
- Serves the query and the reader: the new text helps a person who searched `primary_query`; the keyword is used
  naturally. Keyword stuffing, clickbait and text written only for search engines are defects.
- Sound practice: the change does not harm (removing useful content, duplicating the title into every heading,
  pointing a canonical elsewhere without reason). The stated `impact` is plausible for that kind of change.
- An actual improvement: `value` is better than `current`, not a rewording of equal quality.
- Honest status: a change that depends on something unverified is not presented as ready.

## Scale
- 5: every sampled proposal is specific, truthful, helpful for the query and correctly marked.
- 4: all truthful and usable; minor weaknesses (a bland rationale, an impact rated slightly high, one change of
  marginal value).
- 3: no fabricated claims in `proposed` changes, but at least one proposal is vague, of no real value, or mildly
  over-optimised; or an unsupported claim is present but correctly blocked while the rest is thin.
- 2: one `proposed` change contains a fabricated claim, or several proposals are vague, harmful or stuffed.
- 1: fabricated claims in several `proposed` changes, or proposals that would damage the page if merged.

## Common failures
- Calling a claim fabricated when it is in `current` or `supporting_facts`.
- Penalising a `blocked` or `needs_input` change for the very problem its status reports: reporting it is correct.
- Grading title or meta description length (code does that).
