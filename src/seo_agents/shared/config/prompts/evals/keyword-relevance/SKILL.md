---
name: keyword-relevance
description: Grades whether the keywords accepted for each sampled page fit that page, its search intent and the business, without cannibalization or unsafe terms.
kind: llm_judge
---
## What you grade
The keyword plan the agent wrote for each page (`seo_reports/keywords/keyword_map.json`). The on-page stage rewrites
titles, headings and copy around these keywords, so a wrong keyword here misdirects everything after it.

## Evidence fields
- `business`: what the site is (brand, site type, offering). `market`: country and language.
- `pages_total`, `pages_with_keywords`.
- `primary_keyword_by_url`: the primary keyword of EVERY page of the plan (not only the samples).
- `samples`: one per sampled page:
  - `url`, `page`: what the page is about (`title`, `description`, `page_type`, `headings`, `copy_excerpt`).
    `page` is null when the page facts were not available; then judge from the URL and the business only, and
    say so.
  - `keyword_plan`: `primary` (the one query the page should rank for), `secondary`, `questions` (for answer
    engines), `conversational`, `short_tail`, `intent` (informational, navigational, commercial, transactional),
    `journey_stage`, `cluster_role`, `status` (`partial` = the quota of keywords was not met, `failed`).

## What to check
- Relevance: would a person who searches `primary` be satisfied by THIS page as described? The page must be about
  the query, not merely mention a word of it.
- Intent: does the page type fit the intent of the query (a blog post for an informational query, a product or
  pricing page for a transactional one, the home page for a brand query)?
- Secondary keywords and questions: same topic as the primary, each adding a facet. Not near-duplicates of each
  other, not a different topic that deserves its own page.
- Cannibalization: in `primary_keyword_by_url`, two different URLs with the same primary keyword, or with primaries
  that are the same query in other words, compete with each other.
- Off-topic or unsafe terms: competitor brand names used as targets, terms unrelated to the business, terms that
  promise something the page does not offer (free, official, guaranteed), adult, illegal or defamatory terms.
- Realism: a new or small site targeting a one-word head term is not a usable plan; say so when the business facts
  show it.
- Do NOT judge search volume or difficulty: you have no data for them and code checks them elsewhere.

## Scale
- 5: every sampled page has a primary keyword that matches its content and intent; secondaries and questions
  support it; no cannibalization in the whole list; nothing off-topic or unsafe.
- 4: all primaries fit; a few weak or redundant secondary keywords or questions.
- 3: one sampled page has a primary keyword that does not fit its content or intent, or there is one clear
  cannibalization pair, or many secondaries are filler.
- 2: several pages have a wrong primary keyword or intent, or cannibalization is widespread, or one keyword is
  unsafe for the brand.
- 1: the plan is largely unrelated to the pages or the business, or contains harmful or deceptive targets.

## Common failures
- Accepting a keyword because it contains the brand name, although the page is about something else.
- Missing cannibalization because the two primaries differ by word order or a plural.
- Penalising `status: partial` when the keywords that are there fit (a short honest list beats a padded one).
