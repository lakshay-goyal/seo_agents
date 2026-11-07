---
name: outreach-draft
description: One personalised, approval-gated outreach draft for one qualified off-page prospect (broken link, unlinked mention, resource page, competitor gap, digital PR, guest contribution, partnership).
kind: llm
principles: O1, O2, O3, O4, O5
---
## Inputs (packet)
- `opportunity_type`: which situation this is (see below)
- `channel`: email | contact_form | submission_guidelines
- `client`, `client_page`: the site and the matched page (title, URL, what it covers)
- `publisher`: domain, page title and URL of the external page
- `specifics`: type-specific facts (dead URL + anchor, mention text, guidelines URL, competitors it links to)
- `facts`: the evidence statements with ids; `personalisation`: details the body must mention
- `sender`, `opt_out_sentence`

## By type
- broken_link_building: point out the dead link (quote its anchor and URL) as a favour first; offer the client page
  only as a possible replacement that covers the same subject.
- unlinked_brand_mention: thank them for the mention; suggest a link so readers can find the source.
- resource_page: suggest the client page as a possible addition, in one sentence on why it fits the list.
- competitor_backlink_gap: offer the client page as an additional reference for the page's readers; never mention
  competitors or that they "link to competitors".
- digital_pr: offer the client page as a source for future coverage; offer to answer questions.
- guest_contribution: pitch one original article idea related to `client_page.covers` for their readers; follow
  their guidelines; leave attribution to the editor.
- partnership_reference: ask whether they feature customers / integrations / partners; no link swap.

## Done when
- The body names the publisher page, states the reader benefit, contains no invented facts and ends with the sender
  and the opt-out sentence.
