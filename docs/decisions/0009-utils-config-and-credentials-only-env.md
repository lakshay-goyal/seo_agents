# ADR 0009: `.env` holds credentials only; settings live in `utils/config.py`

Status: accepted (2026-11-13). Reintroduces a top-level `utils/` package, which ADR 0001 removed and ADR 0004 kept
out; the rest of those ADRs stands.

## Context

`.env.example` had grown to about 200 lines. Most entries were not secrets but agent settings: page limits, worker
counts, cache switches, model names, base URLs, budgets. About 76 modules read the environment directly, each with its
own default, so the same setting's default could only be found by searching the code, and a fresh clone needed a long
`.env` before anything ran. The owner wants `.env` to hold only what a person must supply to run the agent:
credentials.

## Decision

1. **`src/seo_agents/utils/env_config.py`** owns every credential (API keys, tokens, OAuth client ids / secrets /
   refresh tokens, logins and passwords, and the account ids that only make sense with them). Credentials are read when
   they are used, never captured at import time. It also loads `.env`.
2. **`src/seo_agents/utils/config.py`** holds every other setting as a named constant, grouped by pipeline stage, with
   the value the agent runs with. Base URLs, model names and API versions are settings, not credentials.
3. **An environment variable with the same name still overrides a setting.** Tests rely on offline switches
   (`SEO_GAP_WORKERS=0`, ...), the host passes run settings into the Docker sandbox through the environment, and a
   person can change one run without editing code. Overrides are not listed in `.env.example`.
4. **`utils/` is a bottom layer**: it imports nothing from `seo_agents`. A test fails when code outside `utils/` reads
   a setting or credential from `os.environ` directly.

## Considered options

- *Keep settings in `shared/config/`* (where model tiers and thresholds already live). Rejected by the owner in favour
  of one obvious `utils/` home for "everything you might configure", separate from the domain tables in
  `shared/config/`.
- *Config file only, no environment overrides.* Rejected: it would break the offline test switches and the
  host-to-sandbox hand-off, and every one-off change would need a code edit.

## Consequences

- `.env.example` lists credentials only; changing a default is a one-line edit in `utils/config.py`.
- Environment variable names are unchanged (they are still the override keys), so existing scripts, CI and the
  sandbox keep working.
- `shared/config/environment_settings.py` is gone; its helpers moved to `utils/env_config.py`.
- Two local (outside the sandbox) behaviours changed because an empty `.env` line used to differ from an unset one:
  `SEO_LIGHTHOUSE` is now `'auto'` (runs when the Lighthouse CLI is installed, as it already did in the sandbox;
  set `SEO_LIGHTHOUSE=0` to skip), and empty `OPENROUTER_SMALL/MID/HAIKU_MODEL` now fall back to the tier models
  instead of sending an empty model id. The sandbox's resolved settings are unchanged.
- `SEO_KEYWORD_RESEARCH` was read by nothing and is gone.
