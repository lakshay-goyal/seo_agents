# ADR 0003: `infrastructure/` for external-service adapters

Status: accepted (2026-11). Package and class names below are historical: superseded by [ADR 0004](0004-pipeline-aligned-layout.md).

## Context

Code that talks to external services was spread across the package:

- the OpenRouter model layer in a top-level `llm/` (plus model-output JSON parsing in `utils/`),
- SEO data providers (DataForSEO, Google Ads, Search Console, autocomplete, Trends, the HTTP cache) in
  `keyword_research/providers/`, mixed with keyword-specific logic (`research_toolkit.py`, `metrics_compute.py`),
- the TypeSafe Jev client in `keyword_research/judge/jev_client.py`.

`onpage/content_studio` also needs SERP data, so it had to reach into `keyword_research/providers`. It was not
clear which modules make network calls and need credentials, and which are pure logic.

## Decision

Put every adapter for a third-party API under `infrastructure/`:

| Package | Contents |
| --- | --- |
| `infrastructure/llm/` | `ChatModelFactory`, tiers, prompt caching, call errors + backoff, usage tracking, `json_parsing` |
| `infrastructure/seo_providers/` | `http_cache` (`HttpTransport`, `JsonCache`), `dataforseo`, `google_ads`, `search_console`, `questions`, `trends` |
| `infrastructure/typesafe/` | `jev_client.py` |

Keyword-specific logic that combines providers stays in the feature: `keyword_research/evidence/`
(`ProviderResearchToolkit`, `metrics_compute`). Prompts and Jev questions stay in `config/prompts/` and
`keyword_research/judge/`.

Rules (checked by `tests/test_import_boundaries.py`): `infrastructure` imports no feature package;
`infrastructure/llm` may import `config` (model tiers) and `runtime` (logging).

Not moved, on purpose: Docker / git / GitHub stay in `sandbox/` (they are the sandbox's whole job), and
Playwright / Lighthouse / PageSpeed stay in `repo_analysis/measurement/` (tightly coupled to the site model, and
`repo_analysis` internals were left unchanged; see ADR 0001). The competitor page fetcher and its DuckDuckGo
fallback stay in `onpage/content_studio/competitor_fetcher.py` because only the content studio uses them. The
`onpage --publish` git push stays in `onpage/output/pr_publisher.py`, and the served-site HTTP probes stay in
`repo_analysis/tools/http/http_probe.py` and `repo_analysis/measurement/served_probes.py` (they talk to the client
site under test, not a third-party API).

## Consequences

- One place to look for "what calls the network with an API key": `infrastructure/` (plus the exceptions
  listed above; [dependency-rules.md](../architecture/dependency-rules.md) has the full table).
- Adapters are reusable by any feature without feature-to-feature imports.
- Tests replace adapters through constructor injection (`KeywordResearchWorkflow(toolkit=..., judge=...)`,
  `ContentWriter(model_factory=...)`), so the suite stays offline.
- Behaviour is unchanged: same classes and the same environment variables; only import paths moved.
