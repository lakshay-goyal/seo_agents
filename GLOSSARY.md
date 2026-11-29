# SEO Agents

An agent that reads a website's source repository, works out how each page is built, and proposes SEO changes,
keyword targets and off-page opportunities as a reports pull request. The client site is never edited directly.

## Exploration (step 3)

**Site model**:
The page-by-page description of a site worked out from its source: every page's URL, head fields, headings, links,
images and where in the source each value can be edited.
_Avoid_: repo model, page model

**Field record**:
One value of a page (a title, a description, a canonical, ...) together with how it was found, how sure the agent
is, and the edit reference for changing it.
_Avoid_: field dict, head entry

**Edit reference**:
Where a page value can be changed: a file and position, a CMS or platform setting, or a data file that feeds a
template.
_Avoid_: edit location, edit target

**Gap**:
A page value whose source location could not be worked out by code alone, and is handed to a small model with a
fixed list of candidates to choose from.
_Avoid_: unknown, missing attribution

**Gap resolution**:
Turning gaps into answered or unanswered tasks and applying the answers to the site model; the model only chooses
among candidates, code derives the edit reference.

**Served site**:
The client site built and served locally for one run, so pages can be fetched and measured.
_Avoid_: preview, local server

**Signal collector**:
A deterministic reader of the source repository that reports one kind of SEO signal (routes, robots rules,
structured data, ...) under a fixed name.
_Avoid_: agent, extractor (the old LLM extractors are deprecated)

**Exploration signals**:
What the signal collectors found, as the site model and later stages receive it: routes, deployment settings,
profile links, large assets and the gaps each collector reported.
_Avoid_: deterministic results, site gaps

**Exploration contract**:
The agreed shape of everything exploration writes to `seo_reports/` and later stages read: field records, edit
references and exploration signals. Changing it changes every reader.

**Exploration report**:
The files under `seo_reports/exploration/` that later stages and people read; an **exploration shard** is one of
those files.

## On-page and technical SEO (step 5)

**Check**:
One on-page, technical or quality-assurance pass over a page that returns findings, advice and change proposals.
Checks run in a fixed order and may read the results of earlier checks.

**Page context**:
Everything a check may know about one page: the page's facts from the exploration report, the site-wide facts of
the run, and the results of the checks that ran before it.
_Avoid_: ctx, page dict

**Site context facts**:
The facts every page of one run shares (all page URLs, other pages' titles, brand, site type), read once per run.

**Change proposal**:
One concrete edit the agent proposes for a page: which field, what value, where to edit it, and why.
_Avoid_: change, suggestion, fix

**Proposal status**:
Where a change proposal stands: `proposed` (ready for review), `blocked` (waiting on a prerequisite or failed the
fact check), or `needs_input` (the site owner must decide).

**Page proposal set**:
All change proposals for one page, from the moment checks propose them to the consolidated, deduplicated set the
report shows. It is the only place a proposal status changes.
_Avoid_: QA output, merged changes

**Change field meaning**:
What one kind of field is for proposals: whether it lives in the head, whether it must differ per page, its default
impact, and which checklist row it fills.

**Fact check**:
The check that compares model-written claims with the page's facts and returns a verdict per proposal; it never
edits another check's proposals.

**Scope gate**:
The rule that a page-specific edit to a file shared by several routes waits for a platform change or for the
owner's decision.

## Keyword research (step 4)

**Keyword plan**:
The researched target keywords of one page (primary, secondary, questions, conversational prompts) with their
evidence. Not to be confused with the keyword placement check's result.
_Avoid_: keyword map (that is the file holding every page's plan)

**Page brief**:
The short description of one page that keyword research generates candidates for.

## Off-page SEO (step 6)

**Opportunity**:
An external site that could reasonably reference the client, with its evidence, score, risk and outreach state.
_Avoid_: prospect, lead

**Outreach ledger**:
The record of every opportunity's state across runs; only people approve or send, and only the live check marks a
link verified.
