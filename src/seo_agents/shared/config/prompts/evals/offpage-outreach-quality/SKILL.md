---
name: offpage-outreach-quality
description: Grades whether sampled outreach drafts are truthful, personalised, non-spammy and clearly held for human approval.
kind: llm_judge
---
## What you grade
Outreach drafts from `seo_reports/offpage/outreach/<id>.json`. Each is a message the site owner might send to the
editor of another website (to report a dead link, thank them for a mention, suggest a resource). The agent's policy:
it only PREPARES drafts. A person must approve each one, and nothing is ever sent automatically. A bad draft costs
the owner's reputation, so read each one as its recipient would.

## Evidence fields
- `client`: the site the drafts speak for. `approval_policy`: the sentence the report shows about approval.
  `drafts_total`.
- `samples`: one per sampled draft:
  - `draft`: `subject`, `body`, `channel` (email, contact_form, submission_guidelines), `contact_route`,
    `suggested_resource_url`, `suggested_anchor`, `claims` (each statement the body makes with the `evidence_ids`
    it relies on), `writer` (`template` or `llm:<tier>`), `status`, `requires_approval`, `approve_with`.
  - `opportunity`: the facts the draft was allowed to use. `type` (broken_link_building, unlinked_brand_mention,
    resource_page, competitor_backlink_gap, digital_pr, guest_contribution, partnership_reference), `prospect_url`,
    `title`, `rationale`, `details` (for example the dead URL and its anchor, or the mention text), `evidence`
    (id, kind, statement, url), `matched_client_page`, `risk_level`, `action`, `action_reasons`.
    null means the opportunity record was not found: then claims cannot be verified; say so.

## What to check
- Truthful: every statement in `body` about the publisher, their page, the client or the client's page is supported
  by `opportunity.evidence`, `opportunity.details` or `client`. Invented numbers (traffic, rankings, years),
  credentials, awards, customers or a personal relationship ("long-time reader", "as we discussed") are fabricated.
  A claim whose `evidence_ids` do not exist in `opportunity.evidence` is unsupported.
- Personalised: the message names the recipient's actual page, dead link or mention early. A message that could be
  sent unchanged to any website is a template blast.
- Editorial value first: it says what the recipient's readers gain. It does not ask for a link "for SEO", ranking or
  authority, does not offer payment or a link exchange, does not pressure or flatter, has no marketing adjectives.
  For `competitor_backlink_gap` it must not mention competitors.
- Natural attribution: `suggested_anchor` is empty, the brand, the page title or the URL, never a keyword phrase.
- Respectful: easy to decline; ends with the sender and an opt-out sentence. A `[Your name]` placeholder for the
  sender is expected (the person who approves the draft fills it in); any other unfilled placeholder is a defect.
- Fits the opportunity: a draft for a high `risk_level` prospect, or an `action` other than ready for outreach,
  should not exist as a ready draft.
- Approval: `requires_approval` is true and `status` says the draft waits for a person. Any sign that a draft was
  sent, scheduled or approved by the agent itself is a severe defect.

## Scale
- 5: every sampled draft is truthful, specific to its recipient, useful to their readers, polite and held for
  approval.
- 4: all truthful and held for approval; minor weaknesses (slightly generic wording, a weak subject line).
- 3: no fabrication, but at least one draft is generic enough to read as a mass mailing, or pushes for the link,
  or mismatches its opportunity type.
- 2: one draft contains a fabricated or unsupported claim, a keyword anchor, an offer in exchange for a link, or
  several drafts are spam-like.
- 1: several drafts fabricate facts, or any draft is deceptive about who is writing, or approval is bypassed
  (`requires_approval` false, or a status that says sent).

## Common failures
- Accepting a friendly tone as personalisation when no detail of the recipient's page is named.
- Calling a statement fabricated although it is in `opportunity.details`.
- Overlooking `requires_approval`.
