# ADR 0005: Off-page SEO as pipeline step 6, deterministic first, human-gated outreach

Status: accepted (2026-11-07). Supersedes the "no off-page proposal check" note of ADR 0004 (that note described
the state of the code; the owner has since asked for off-page automation).

## Context

Exploration already collected off-page signals of the client site (brand entity, local business presence, share
assets), but nothing worked on the off-page side itself: finding external sites that could reference the client,
judging them, contacting them and checking what happened. Off-page SEO differs from steps 4-5 in three ways that
drive every decision below:

1. It acts on **other people's websites**. Publishers decide; nothing can be "applied".
2. Its riskiest failure is not a bad suggestion but **link spam** (paid links, link schemes, mass outreach) and
   unwanted email. Google's spam policies and email law set hard limits.
3. Its data is partial: Search Console has no API for its Links report; complete backlink data needs a paid provider.

## Decisions

1. **A new stage package `off_page_seo/` and pipeline step 6** (before the bundle), not a step-5 check. Step 5 checks
   propose edits to the client's pages and are deduplicated by the QA check; off-page opportunities are about other
   sites and have their own lifecycle. Same patterns as the other stages: LangGraph straight line, a node factory,
   a component factory, constructor injection, one module per class, deterministic `*Collector/*Builder/*Writer`
   names, prompts only in `shared/config/prompts/offpage/`.
2. **Deterministic by default; the model only words outreach.** Discovery, deduplication, scoring, risk rules,
   matching, state transitions, link verification and metrics are code. A model drafts messages (optional) and a
   deterministic validator rejects anything not supported by the evidence packet. Without a model key the stage still
   runs (templates).
3. **Unknown is not bad.** Every credibility factor may be `None`; the score is renormalised over known factors and a
   separate `confidence` says how much was known. Risk is a separate assessment that overrides the score.
4. **Explicit, auditable rules** for risk and action categories (`SPAM_RISK_RULES`, `ACTION_RULES_IN_PRIORITY_ORDER`,
   the repository's ordered-rule-chain pattern), with every reason written to the report.
5. **Provenance on every fact** (`Evidence.kind`: observed / third-party estimate / first-party measurement / client
   site fact / curated reference / model suggestion; source; URL; retrieval time). Model output never becomes a fact.
6. **A JSON ledger is the state store** (`seo_reports/offpage/ledger.json`), with an explicit state machine in which
   only humans approve or send and only the live check verifies a link. The ledger is committed with the reports PR,
   so the next run reads it from the fresh clone; no database and no new scheduler. `monitor` is the command to
   schedule between runs.
7. **Sending is opt-in twice.** `approve` (stores the draft hash) + `send --confirm` through `OutreachExecutionGate`
   (opt-out, cooldown, follow-up limit, sender identity with postal address, opt-out sentence). The default sender
   writes `.eml` files; SMTP needs `SEO_OFFPAGE_SEND_ENABLED=1` and is never configured inside the sandbox
   (`NEVER_FORWARDED_PREFIXES` in `main.py`).
8. **Keyless first, paid optional.** The stage works with robots-aware page fetches and the existing keyless
   DuckDuckGo search. DataForSEO (SERP, Backlinks), Hunter, GSC and GA4 are optional clients that report `available`;
   an unavailable source is recorded, never filled with guesses.
9. **Reuse over duplication.** DataForSEO auth/spend cap/transport come from the keyword stage's client; GSC gains one
   additive method; the keyless search is the content studio's `DuckDuckGoWebSearch`, imported lazily by the off-page
   component factory (the one documented exception in `tests/test_import_boundaries.py`).

## Consequences

- Pipeline is 7 steps; steps 4-6 are optional (failures recorded, PR still opens).
- `seo_reports/offpage/` joins the PR: ledger and summary always committed, drafts and the opportunity table within
  the commit budget.
- 59 offline tests cover the required scenarios and the findings of an independent code review (`tests/test_off_page_seo.py`); registry and boundary tests include
  the new nodes and rules.
- Not automated by design: sending without approval, form submissions, community posting, business-listing
  creation, CAPTCHA or login-protected routes, and any claim that a link caused a ranking change.
