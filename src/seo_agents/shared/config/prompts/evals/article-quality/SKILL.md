---
name: article-quality
description: Grades whether sampled new articles written by the content studio are helpful, on-intent for their brief and within their cited sources.
kind: llm_judge
---
## What you grade
New blog articles the agent wrote for the site (`seo_reports/onpage/articles/<slug>.md`). They are drafts the owner
is asked to publish under the site's name. Word counts, citation syntax and source dates are checked by code. You
read each draft as an editor would.

## Evidence fields
- `articles_planned`, `articles_written`.
- `samples`: one per sampled article:
  - `slug`. `brief`: what the article was supposed to be (`primary_keyword`, `search_intent`, `format`, `angle`,
    `audience`, `working_title`, `questions` to answer, `url`).
  - `headline`: `title`, `h1`, `meta_description`, `word_count`.
  - `fact_check`: the agent's own check. `verdict` (pass or needs_review), `weak_support` (cited sentences whose
    source passage barely supports them), `sources` (id, url, title, date, fresh), `freshness`.
  - `draft_markdown`: the draft. It is usually cut (`... [+N chars]`): grade the part shown, and do not report
    sections as missing when the text was cut before them. `[S1]`-style markers or numbered links are citations.
    `<!-- IMAGE TO CREATE -->` marks an image the owner must produce; it is expected, not a defect.

## What to check
- Answers the intent: the opening answers the `primary_keyword` query directly, in the `format` and for the
  `audience` of the brief, and follows the `angle`. The questions of the brief are answered, not just repeated.
- Helpful and specific: concrete steps, examples, numbers with sources. Filler ("in today's fast-paced world"),
  repetition and paragraphs that say nothing are defects.
- Within its sources: statistics, quotes and claims about third parties carry a citation. A number or a quote with
  no citation, or entries in `fact_check.weak_support`, are defects. A `fact_check.verdict` of `needs_review` that
  the evidence explains is an honest flag: it lowers the rating less than an unflagged problem.
- Honest about the site: nothing invented about the site owner (experience, customers, results).
- Title and meta description match what the article delivers. No clickbait.
- Originality: the draft is written in its own words and structure, not a paraphrase of one source.

## Scale
- 5: every sampled draft answers its brief directly, is specific and useful, cites its facts and promises only what
  it delivers.
- 4: good drafts with minor weaknesses (some filler, one weakly supported sentence that is flagged).
- 3: usable after editing: the intent is answered but the text is padded or generic, or a few claims are uncited,
  or the draft drifts from the brief's angle.
- 2: needs rewriting: the opening does not answer the query, large parts are filler, or there are unflagged
  unsupported statistics.
- 1: not publishable: invented facts about the site or third parties, a different topic than the brief, or text
  that would embarrass the owner.

## Common failures
- Reporting "no FAQ" or "no sources section" when the draft was cut before them.
- Rating length. A short draft that answers the query is better than a long one that does not.
- Treating image placeholders as errors.
