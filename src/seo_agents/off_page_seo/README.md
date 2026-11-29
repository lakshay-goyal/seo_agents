# off_page_seo: step 6 of the pipeline

Finds legitimate places on **other people's websites** that could reasonably reference the client site, judges each
one with transparent rules, prepares outreach a person must approve, verifies links that really appear, and measures
what happened. Output: `seo_reports/offpage/`.

```
python -m seo_agents.off_page_seo run <seo_reports dir> [--site-url URL] [--competitor DOMAIN ...] [--strategies a,b]
python -m seo_agents.off_page_seo monitor <seo_reports dir>          # repeatable live link checks + measurement
python -m seo_agents.off_page_seo list | show | approve | reject | send | mark-sent | respond | placement ...
```

Nothing in this stage sends an email, submits a form, posts in a community or edits a listing on its own. Every
external action is a CLI subcommand a person runs, and `send` passes an execution gate (see "Outreach approval").

## 1. Off-page vs on-page vs technical SEO

| | Technical SEO (step 5) | On-page SEO (step 5) | Off-page SEO (this step) |
| --- | --- | --- | --- |
| Question | Can search engines crawl, render and index the site? | Does each page serve its searcher's intent? | Do other credible sites reference it? |
| Whose pages | the client's | the client's | **other people's** |
| Who decides | the client's developers | the client's editors | **independent publishers** |
| Output here | change proposals | change proposals | opportunities, evidence, drafts, a ledger of real links |

Because publishers decide, off-page work cannot be "applied" like an on-page change. The tool's job is to find the
few opportunities where a reference would genuinely help the publisher's readers, and make them easy to act on.
Google's own guidance is the boundary: links meant to manipulate rankings are link spam
([spam policies](https://developers.google.com/search/docs/essentials/spam-policies)); paid or sponsored links must be
qualified with `rel="sponsored"` or `rel="nofollow"`
([qualify outbound links](https://developers.google.com/search/docs/crawling-indexing/qualify-outbound-links)).
More links are not automatically better: a handful of relevant, editorial references beats many irrelevant ones.

## 2. The run, node by node (`off_page_seo_workflow.py`)

```
load -> competitors -> discover -> deduplicate -> evaluate -> prioritize -> outreach -> ledger -> monitor -> measure -> write
```

Each node is one step method of `OffPageSeoWorkflow` (`load_target_site`, `collect_competitors`, ...,
`write_reports`); `steps_in_graph_order()` pairs every node name with its step and is where the graph is wired.

| Node | Deterministic or model | What it does |
| --- | --- | --- |
| `load` | deterministic | `TargetSiteProfileBuilder` reads `seo_reports/` (exploration + `keywords/keyword_map.json`): brand, topics, pages, linkable assets, outbound domains, local-business signals; opens the ledger |
| `competitors` | deterministic | business vs search vs link-profile competitors, each with evidence |
| `discover` | deterministic | 9 strategies (below), each failure isolated |
| `deduplicate` | deterministic | one opportunity per prospect, all sources' evidence kept |
| `evaluate` | deterministic | fetch/parse prospect pages, 6 weighted factors, separate spam-risk rules |
| `prioritize` | deterministic | best client page, action category, priority, effort estimate |
| `outreach` | **model** (optional) + deterministic validator | public contact route, personalised draft, validation, template fallback |
| `ledger` | deterministic | idempotent upsert into `ledger.json` (state machine) |
| `monitor` | deterministic | live checks of reported / verified links |
| `measure` | deterministic | funnel, backlinks, GA4 referrals, Search Console windows |
| `write` | deterministic | `seo_reports/offpage/` |

The model is used only where language work is needed (wording a short message). Validation, deduplication,
scoring, state changes, link checks and metrics are code, because code is repeatable, free and auditable.

## 3. Discovery strategies (`opportunity_discovery/`)

| Strategy | How it finds candidates | How it is validated | Needs |
| --- | --- | --- | --- |
| Competitor backlink gap | referring domains that link to a competitor but not to the client (`backlinks/domain_intersection` with `exclude_targets`); sites linking to several competitors rank first; the linking page is looked up | publisher page inspected and scored like every other prospect | DataForSEO + Backlinks subscription |
| Resource pages | search `<topic> resources`, `<topic> "useful links"` | page must look curated (resource heading + ≥5 outbound links), not a link directory, not already linking | web search |
| Broken links | (a) provider: backlinks pointing to a competitor URL that answers 4xx; (b) keyless: outbound links on the clean resource pages, status-checked | page re-fetched: link still there; dead URL re-checked: still 404/410 (403/429/timeouts are **not** broken) | web search (+ provider) |
| Unlinked brand mentions | search `"Brand" -site:client.com` | brand must appear in the **visible text**; pages already linking are recorded as existing links; short single-word brands need a second signal (domain or topic) | web search + a known brand |
| Digital PR | linkable-asset inventory of the client + search `<topic> statistics / study` | editorial page (author or date) that cites data | web search |
| Guest contributions | search `<topic> "write for us"` / `"contributor guidelines"` | visible guidelines; link-selling phrases and "we accept casino/CBD/essays" become risk findings | web search |
| Partnerships | external domains the client already links to | real relationship visible on the client's site; never a link swap | exploration only (+ search for a partner page) |
| Business citations | curated list: Google Business Profile, Bing Places, Apple Business Connect, Yelp (local); G2, Capterra (saas) | only when exploration found local signals or the site is saas; always a manual verification task | nothing |
| Community distribution | curated communities per site type | manual task; links there are ugc/nofollow: the goal is readers, not ranking credit | nothing |

## 4. How publisher credibility is evaluated (`opportunity_evaluation/`)

Six factors, each a value 0..1 **or `None` when there is no data** (weights are prioritisation heuristics, configurable
with `SEO_OFFPAGE_SCORE_WEIGHTS`, and are not Google ranking factors):

| Factor | Weight | Evidence used |
| --- | ---: | --- |
| Topical relevance | 30% | cosine similarity of prospect text and client topics (shared terms are cited) |
| Editorial quality | 20% | author/byline, date, substantial text, moderate outbound linking, no commercial anchors |
| Organic visibility | 15% | third-party domain rank estimate (several estimates: median; big spread = conflict) |
| Audience & geography | 15% | page language vs market language, ccTLD vs market country |
| Link-profile quality | 10% | third-party spam score (inverse) |
| Trust & transparency | 10% | https, about, contact, privacy, editorial-policy links |

```
score      = 100 × Σ(weight × value over factors WITH data) / Σ(weight of factors WITH data)
confidence =       Σ(weight of factors WITH data) / Σ(all weights)
```

Example: relevance 0.9, editorial 0.8, trust 0.7, provider factors unknown → score = 100 × (.27+.16+.07)/.60 = 83.3,
confidence .60. Unknown never counts as bad: a small blog we could not measure is not a spam site.

### Why authority metrics alone are insufficient

Domain Rating / Authority-style numbers are estimates from a vendor's own crawler. They can be inflated by manipulated
links, they say nothing about whether the site is about your topic, and a powerful but irrelevant site sends neither
relevant readers nor a meaningful reference. That is why relevance carries the biggest weight, why a "strong"
authority on a page that sells links is reported as a **conflict**, and why `high_authority_irrelevant` is a finding.

### Spam-risk checks (`spam_risk_rules.py`)

All rules run; the highest level wins; risk is kept **separate** from the score and overrides it:

- **critical → rejected**: link-selling phrases ("buy a guest post", "link insertion", "$50 per post"), spam/hacked
  vocabulary unrelated to the topic, ≥3 hidden outbound links, parked domain, link-farm footprint (dense outbound links
  to 50+ domains with commercial anchors)
- **high → manual review**: accepts unrelated niches, ≥30% commercial anchors, provider spam score ≥60, link directory
- **medium → shown to the reviewer**: authoritative but off-topic, noindex page, ambiguous brand mention, the
  competitor link was `sponsored`, no transparency

### Action categories (`opportunity_prioritizer.py`, first matching rule wins)

`rejected` (critical risk, already links, known low value) · `manual_review` (high risk, conflicting data, community
posts) · `requires_additional_verification` (citations, ambiguous mentions, too little data, no public contact route)
· `requires_new_content_research` (no client page fits) · `requires_content_improvement` (a page fits loosely) ·
`ready_for_outreach` (score ≥ 55, low risk, good page match).

## 5. How content relevance shapes outreach (`opportunity_matcher.py`)

Each opportunity is compared with every client page's topic text. What is compared depends on the type: for a broken
link only the dead link's anchor and **its own sentence** (not the publisher's surrounding paragraphs); for a mention
the text around the mention; for a gap prospect the linking page title and the anchor it gave the competitor. Below
similarity 0.10 there is no fitting page (research content that would genuinely replace or deserve the reference);
below 0.22 the page should be improved before it is pitched. Pitching an unrelated page is exactly the
"same pitch everywhere" pattern that publishers ignore.

## 6. Outreach approval and execution (`outreach_preparation/`, `outreach_ledger/`)

1. **Contact route** (`contact_route_finder.py`): guidelines page, a role-based address published on the page
   (`editor@`, `press@`, ...), the site's contact page, then optional Hunter. Personal addresses only with
   `SEO_OFFPAGE_ALLOW_PERSONAL_CONTACTS=1`. No route → `requires_additional_verification`.
2. **Packet** (`outreach_packet_builder.py`): the only facts a draft may use, each with an evidence id.
3. **Draft**: model (`offpage.outreach-draft`, small tier, escalation after two rejections) or deterministic template.
4. **Validator** R1–R9 (`outreach_draft_validator.py`): personalised, no new numbers, no "dofollow / PageRank / we can
   pay / link exchange", no invented relationships or awards, anchor = brand / page title / URL only, opt-out sentence,
   claims cite evidence, suggested URL = the matched page.
5. **Ledger**: the draft enters as `outreach_prepared`. One draft per publisher per run; opted-out domains and
   domains contacted in the last 90 days are skipped.
6. **Human approval**: `approve <id> --by NAME` stores the hash of the draft's content. `edit <id> --by NAME
   --body-file F` rewrites it (e.g. replaces `[Your name]`) and withdraws any approval; any other change to the text,
   even by hand in `ledger.json`, also stops the approval from matching.
7. **Execution gate** (`outreach_execution_gate.py`): `send <id> --confirm` checks status, that the draft did not
   change after approval, email channel, opt-out / cooldown, sender name + email + postal address configured, no
   `[Your ...]` placeholders, opt-out sentence. Default sender writes an `.eml` file to `seo_reports/offpage/outbox/`;
   SMTP only with `--smtp` and `SEO_OFFPAGE_SEND_ENABLED=1`. At most one follow-up, at least 7 days later.
8. `respond <id> --kind positive|negative|neutral|opt_out`; opt-out suppresses the domain and address for good.

## 7. How live backlinks are verified (`backlink_monitoring/`)

`placement <id> --url PAGE` records that a publisher says the link is live. The next `run` or `monitor` fetches the
page **without cache** and records: HTTP status and redirects, whether an `<a>` points to the client domain (expected
URL first), its anchor and `rel` (`sponsored` > `ugc` > `nofollow` > followed), page-level `noindex` / `nofollow`
(meta robots and `X-Robots-Tag`), a canonical pointing elsewhere, and the text around the link (hashed).

State machine (`outreach_status_transitions.py`): `prospect_discovered → outreach_prepared → outreach_approved →
outreach_sent → response_received → placement_reported → placement_verified ↔ placement_changed → placement_lost`.
Only the live check can make a link `placement_verified`; a prospect is never counted as an acquired backlink. One
failed request does not mark a link lost (two in a row do; a 404/410 page does immediately).

## 8. Measurement (`performance_measurement/`)

| Section | Source | Kind |
| --- | --- | --- |
| funnel (discovered → qualified → prepared → approved → sent → replies → verified) | ledger | internal records |
| unique verified referring domains, new / lost links, rel distribution | live checks | observed |
| per opportunity type: sent vs verified | ledger | observed (small numbers: indicative) |
| effort hours | per-type table | **estimate** |
| referral sessions, engaged sessions, key events per verified linking domain | GA4 Data API | first-party |
| clicks / impressions of each target page 28 days before vs after the first verification | Search Console API | first-party, **correlation only** |

A missing source is reported as `available: false` with the reason. No link is credited with a ranking change.
Search Console has no API for its Links report, so this stage never claims a complete backlink inventory.

## 9. External APIs

| Service | Needed? | Env | Used for |
| --- | --- | --- | --- |
| Public web (robots-aware fetch) | **yes** (keyless) | `SEO_OFFPAGE_FETCH`, `SEO_OFFPAGE_HOST_DELAY` | inspecting prospects, link status, verification |
| DuckDuckGo HTML search | default search (keyless) | `SEO_OFFPAGE_SEARCH=0` turns searching off | discovery queries |
| DataForSEO SERP | optional (paid) | `DATAFORSEO_LOGIN/PASSWORD` | replaces DuckDuckGo when set (`SEO_OFFPAGE_SEARCH_PROVIDER=duckduckgo` to keep it) |
| DataForSEO Backlinks | optional (paid, separate subscription) | same credentials | competitor gap, broken competitor backlinks, spam scores, domain rank |
| Hunter Domain Search | optional | `HUNTER_API_KEY` | role-based publisher addresses |
| Search Console | optional | `GSC_*` | page clicks / impressions windows |
| GA4 Data API | optional | `GA4_PROPERTY_ID`, `GA4_CLIENT_ID/SECRET/REFRESH_TOKEN` (falls back to `GSC_*` OAuth) | referral sessions |
| OpenRouter | optional | `OPENROUTER_API_KEY`, `SEO_OFFPAGE_LLM_OUTREACH=0` to force templates | outreach wording |
| SMTP | optional, local CLI only | `SEO_OFFPAGE_SEND_ENABLED=1`, `SEO_OFFPAGE_SMTP_*`, `SEO_OFFPAGE_SENDER_*` | sending an approved message |

SMTP settings are never forwarded into the analysis sandbox (`main.py` `NEVER_FORWARDED_PREFIXES`).

Personal data: `ledger.json` is committed with the reports PR (it carries state between runs) and holds contact
routes, draft bodies and reply notes. By default those routes are role-based addresses or contact pages only. With
`SEO_OFFPAGE_ALLOW_PERSONAL_CONTACTS=1`, named addresses would land in the client repository's git history: then keep
the ledger outside the repository (`SEO_OFFPAGE_LEDGER` / `--ledger`) or do not merge it.

## 10. Configure and test locally

```sh
python -m pytest tests/test_off_page_seo.py -q         # offline: fake web, fake search, fake providers, fake model
python -m seo_agents.off_page_seo run path/to/seo_reports --strategies resource_page,unlinked_brand_mention
```

Budgets: `SEO_OFFPAGE_MAX_SEARCH_QUERIES` (20), `_MAX_PAGE_FETCHES` (60), `_MAX_LINK_CHECKS` (120),
`_MAX_PROSPECTS_PER_STRATEGY` (25), `_MAX_OUTREACH_DRAFTS` (10). Thresholds: `SEO_OFFPAGE_READY_SCORE` (55),
`_MIN_SCORE` (30). Compliance: `SEO_OFFPAGE_FOLLOW_UP_LIMIT` (1), `_FOLLOW_UP_DAYS` (7), `_DOMAIN_COOLDOWN_DAYS` (90).
Ledger: `SEO_OFFPAGE_LEDGER` or `--ledger` (default `seo_reports/offpage/ledger.json`).

Continuous monitoring uses no new scheduler: the ledger is committed with the reports PR, so the next pipeline run
reads it from the fresh clone; between runs schedule `python -m seo_agents.off_page_seo monitor <seo_reports>` with
cron, CI or a scheduled agent.

## 11. Reading the reports (`seo_reports/offpage/`)

- `summary.md`: start here. "Data sources not used" tells you what the run could not know.
- `opportunities.csv`: sort by `priority`; `action` says the next step; `reasons` says why.
- `opportunities.json`: per opportunity the evidence (`kind`: observed / third_party_estimate /
  first_party_measurement / client_site_fact / curated_reference / model_suggestion, with URL and `retrieved_at`), the
  six factors with notes, risk findings, missing data and conflicts.
- `outreach/<id>.json`: drafts awaiting approval, with the command to approve.
- `ledger.json`: the state of every prospect over time. `monitoring.json` / `measurement.json`: this run's checks.

## 12. Automated vs human decisions

Automated: searching, fetching, parsing, scoring, risk rules, deduplication, matching, drafting, validating,
ledger bookkeeping, link checks, metric collection. Human: approving and sending each message, answering replies,
recording responses and placements, creating any new content, claiming business listings (owner verification),
posting in communities, and every editorial decision on the publisher's side.

## 13. Worked example

1. **Discovery**: search `web performance resources` returns `pub.example/resources`; the page has a "Resources"
   heading, 12 outbound links, an author and a date. One outbound link, "caching strategies explained", answers 404.
2. **Two opportunities**: a resource-page opportunity and a broken-link opportunity on the same page
   (`also_found_as` links them, so the publisher is contacted once).
3. **Evaluation**: relevance 0.92, editorial 0.85, trust 0.75, no backlink provider → score 87, confidence 0.60,
   risk low (no link-selling phrases, 0% commercial anchors).
4. **Matching**: the dead link's sentence ("…see caching strategies explained for details") best matches the client's
   "Web performance guide" (headings include "Caching strategies"), similarity 0.31 → `ready_for_outreach`.
5. **Outreach**: `editor@pub.example` is published on the page. Draft: "I noticed the link 'caching strategies
   explained' points to … which no longer loads… If you are looking for a replacement, Web performance guide (…)
   covers the same subject." Validator passes; ledger: `outreach_prepared`.
6. **Approval**: `approve opp_… --by Ada`, then `send opp_… --confirm` writes the `.eml` (sender identity set).
7. **Reply**: `respond opp_… --kind positive`; the editor says it is live: `placement opp_… --url https://pub.example/resources`.
8. **Verification**: next `monitor`: link found, anchor "Web performance guide", followed → `placement_verified`.
9. **Measurement**: 28 days later GA4 shows referral sessions from `pub.example`; Search Console shows the guide's
   clicks before vs after, labelled as correlation only.
