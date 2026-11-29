"""Agent configuration: every setting that is not a credential, with the value the agent runs with.

Each setting is one UPPER_CASE constant named exactly like the environment variable that may override it. Change a
value here to change how every run behaves; set an environment variable of the same name to change one run (tests,
the host forwarding a setting into the sandbox container, a quick experiment). Credentials (API keys, tokens,
passwords, account ids) are not here: they live in the .env file and are read by utils/env_config.py.

A value of None means "not set": the code that reads it then uses the behaviour its comment describes.

Readers (each reads the environment at call time, so tests can patch os.environ):

    setting_text(name)                       the override as written, else the value below as text
                                             (True -> '1', False -> '0', None -> None)
    setting_int(name) / setting_float(name)  setting_text converted to a number
    setting_flag(name)                       on / off: off for 0, false, no, off (any case); empty -> the value below
    setting_flag_where_empty_means_off(name) on / off: off for '0', '', 'false', 'False'
    setting_default(name)                    the value below, ignoring the environment
    setting_is_overridden(name)              True when an environment variable of that name is set (even to '')

By default an EMPTY override is a value of its own (`setting_text` returns '', `setting_int` raises ValueError), the
same as os.getenv(name, default) did; pass empty_means_default=True where an empty value should mean "use the value
below" (the old `os.getenv(name) or default`). Every reader takes `environment=` (a mapping) for code that reads a
given environment instead of the process environment.

This module is a bottom layer: it imports only the standard library.
"""

import os
from pathlib import Path

_SEO_AGENTS_CACHE_DIR = Path.home() / '.cache' / 'seo_agents'

# ================================================================ sandbox, pipeline switches and the reports PR
# Deployed or preview origin to measure (rendered DOM, raw HTML, links, Lighthouse). None = measure nothing live
# unless the repository has pre-built static output.
SEO_SITE_URL = None
# Provision Playwright/Chromium + Lighthouse in the sandbox and render pages (the --render flag sets it).
SEO_RENDER = False
# Install, build and serve the repository inside the sandbox, time-boxed and best effort (the --build flag sets it).
SEO_BUILD = False
# Also run the 7 legacy LLM category extractors (the site model covers their data).
SEO_RUN_LLM_AGENTS = False
# Per-run sandbox container limits ('0' = no limit).
SEO_SANDBOX_CPUS = 4
SEO_SANDBOX_MEMORY = '8g'
SEO_SANDBOX_PIDS = 4096
# Keep one named container across runs (development only).
SEO_SANDBOX_REUSE = False
# Unprivileged user that runs install/build/preview inside the sandbox. The host sets it for the container;
# None = run as the current user.
SEO_BUILD_USER = None
# PR contents: only the summary / manifest + on-page proposals within this byte budget are committed.
SEO_PR_COMMIT_BUDGET = 50000
# Commit every JSON report file instead (ignores the budget).
SEO_PR_COMMIT_FULL = False
# Branch name of the reports PR. None = a new per-run branch.
SEO_PR_BRANCH = None

# ================================================================ codebase exploration and the site model
# Max URLs measured (manifest + crawl) and parallel measurement workers. SEO_MEASURE_WORKERS also caps the site-model
# graph concurrency; set it to an empty value to use the larger of 4 and SEO_GAP_CONCURRENCY instead.
SEO_MAX_PAGES = 200
SEO_MEASURE_WORKERS = 4
# Max crawl click depth from /.
SEO_MAX_CRAWL_DEPTH = 10
# Link status checks (internal: all; external: this sample size).
SEO_CHECK_LINKS = True
SEO_EXTERNAL_LINK_SAMPLE = 50
# Committed build output (dist/, out/): auto = serve only when no build runs (flagged as possibly stale),
# 1 = prefer it over building, 0 = never serve it.
SEO_MEASURE_PREBUILT = 'auto'
# Stamp data-seo-src="file:line:col" on rendered elements of plain Vite apps (temporary wrapper config; client files
# are not edited). Best effort; other stacks fall back to string-match attribution.
SEO_INSTRUMENT = False
# Long-lived Chromium render threads.
SEO_RENDER_BROWSERS = 2
# Cheap-model gap workers (also need OPENROUTER_API_KEY): attribution ties, computed metadata, topic/intent, E-E-A-T
# classification, dynamic instances, unknown-framework adapters.
SEO_GAP_WORKERS = True
SEO_GAP_CONCURRENCY = 6
SEO_GAP_MAX_TASKS = 200
SEO_TOPIC_MAX_PAGES = 40
SEO_EEAT_MAX_PAGES = 20
# Folder of the gap-answer cache (answers are cached by packet hash); '0' turns the cache off.
SEO_GAP_CACHE = str(_SEO_AGENTS_CACHE_DIR / 'gap')
# Folder of the learned route-adapter cache.
SEO_ADAPTER_CACHE = str(_SEO_AGENTS_CACHE_DIR / 'adapters')
# Legacy LLM category extractors: 'agent' needs an OpenRouter model with tool calling; 'static' is the legacy offline
# extractor.
SEO_EXPLORATION_MODE = 'agent'
# Repository tools are removed after this many model rounds; final output remains available.
SEO_MAX_DISCOVERY_ROUNDS = 12
# Repair rounds, tool calls per extractor and extractors run in parallel.
SEO_REPAIR_ROUNDS = 4
SEO_MAX_TOOL_CALLS = 60
SEO_AGENT_CONCURRENCY = 4
# Disable optional summaries and reject the agent exploration mode.
SEO_NO_LLM = False

# ================================================================ web vitals (docs/web-vitals.md)
# Lighthouse per representative URL (Lighthouse 13 on Node >= 22.19, else 12): 'auto' / '1' = run it when the CLI is
# installed, '0' = skip, 'npx' = use `npx lighthouse`. PAGESPEED_API_KEY runs PageSpeed Insights instead when the CLI
# is missing and the URL is public.
SEO_LIGHTHOUSE = 'auto'
# Lighthouse runs per form factor (every metric is the median of the runs), representative pages, pages in parallel.
SEO_LIGHTHOUSE_RUNS = 3
SEO_LIGHTHOUSE_MAX_PAGES = 12
SEO_LIGHTHOUSE_CONCURRENCY = 2
# Public production origin CrUX should report on when the measured site is local, e.g. https://www.example.com.
# None = the served URL when it is public, else the hosts declared in the source.
SEO_WEB_VITALS_FIELD_ORIGIN = None
# CrUX History API weekly trend for the origin.
SEO_WEB_VITALS_HISTORY = True
# Budgets: a JSON file path or inline JSON, e.g. {"mobile": {"lcp_ms": 2500, "script_bytes": 300000}}, merged with
# the defaults in shared/config/performance_budgets.py. None = those defaults.
SEO_WEB_VITALS_BUDGETS = None
# In-browser Web Vitals probe on rendered pages, and its synthetic disclosure-widget clicks.
SEO_WEB_VITALS_PROBE = True
SEO_WEB_VITALS_INTERACTIONS = True

# ======================================================== keyword research (python -m seo_agents.keyword_research)
# Target market (DataForSEO location_code / Google Ads geo target; 2840 = United States).
SEO_KEYWORD_COUNTRY = 'US'
SEO_KEYWORD_LOCATION_CODE = 2840
SEO_KEYWORD_LANGUAGE = 'en'
# generate -> enrich -> judge iterations per page, pages researched in parallel, max pages.
SEO_KEYWORD_MAX_ITERATIONS = 4
SEO_KEYWORD_CONCURRENCY = 3
SEO_KEYWORD_MAX_PAGES = 25
# Generator (LLM, needs OPENROUTER_API_KEY): forced starting tier (None = each skill's own tier), reasoning effort on
# the mid tier, token cap (reasoning + output), validation attempts.
SEO_KEYWORD_TIER = None
SEO_KEYWORD_REASONING_EFFORT = 'low'
SEO_KEYWORD_MAX_TOKENS = 12000
SEO_KEYWORD_ATTEMPTS = 3
# Provider response cache, its folder and age limit in days.
SEO_KEYWORD_CACHE = True
SEO_KEYWORD_CACHE_DIR = '.cache/keyword_research'
SEO_KEYWORD_CACHE_TTL_DAYS = 14.0
# Autocomplete question expansion and max suggestion requests.
SEO_KEYWORD_AUTOCOMPLETE = True
SEO_KEYWORD_AUTOCOMPLETE_MAX = 40
# One SERP fetch per enriched keyword (off: SERP intent / features / authority become unknown).
SEO_KEYWORD_ENRICH_SERP = True
# Hard stop on provider spend per run (USD). None = no cap.
SEO_KEYWORD_MAX_SPEND = None
# Competitor URLs per page, reverse keywords per URL, competitor keywords enriched up front.
SEO_KEYWORD_COMPETITOR_URLS = 3
SEO_KEYWORD_COMPETITOR_KEYWORDS = 100
SEO_KEYWORD_COMPETITOR_ENRICH = 30
# Expansion limits: related keywords and questions per seed.
SEO_KEYWORD_EXPAND_LIMIT = 50
SEO_KEYWORD_QUESTION_LIMIT = 30
# Cannibalization guard: same-intent probability, token overlap, shared SERP URLs, max keyword pairs judged.
SEO_KEYWORD_SAME_INTENT = 0.7
SEO_KEYWORD_OVERLAP = 0.5
SEO_KEYWORD_SERP_OVERLAP = 4
SEO_KEYWORD_MAX_INTENT_PAIRS = 200
# Google Ads API version used by the Keyword Planner client.
GOOGLE_ADS_API_VERSION = 'v26'
# TypeSafe Jev judge model.
TYPESAFE_MODEL = 'jev-latest'
# Site authority used by the judge's difficulty expectations: low | medium | high.
KEYWORD_SITE_AUTHORITY = 'low'

# ============================ on-page SEO and the content studio (python -m seo_agents.seo_optimization)
# Pages optimised and pages worked on in parallel.
SEO_ONPAGE_MAX_PAGES = 50
SEO_ONPAGE_CONCURRENCY = 4
# Content writer: forced starting tier (None = each skill's own tier), reasoning effort on the mid tier (mid endpoints
# reject 'none'), token cap (reasoning + output), validation attempts.
SEO_ONPAGE_TIER = None
SEO_ONPAGE_REASONING_EFFORT = 'low'
SEO_ONPAGE_MAX_TOKENS = 16000
SEO_ONPAGE_ATTEMPTS = 3
# The E-E-A-T / AEO advice check (a model call per page).
SEO_ONPAGE_ADVICE = True
# New articles to plan and write (0 = off) and the article writer's token cap (a full article is long).
SEO_ONPAGE_ARTICLES = 3
SEO_ARTICLE_MAX_TOKENS = 24000
# Competitor research: network fetches, the keyless DuckDuckGo search fallback, pages fetched per topic, largest page.
SEO_CONTENT_FETCH = True
SEO_CONTENT_SEARCH = True
SEO_CONTENT_COMPETITORS = 5
SEO_CONTENT_MAX_BYTES = 2_000_000
# Competitor page cache folder and lifetime in days.
SEO_CONTENT_CACHE_DIR = '.cache/onpage_content'
SEO_CONTENT_CACHE_TTL_DAYS = 7.0

# ================================================================ off-page SEO (python -m seo_agents.off_page_seo)
# Works keyless: robots-aware page fetches + DuckDuckGo HTML search. Nothing is sent without `approve` + `send --confirm`.
# Network fetches and web searching.
SEO_OFFPAGE_FETCH = True
SEO_OFFPAGE_SEARCH = True
# 'auto' = DataForSEO when configured, else DuckDuckGo; 'duckduckgo' forces the keyless search.
SEO_OFFPAGE_SEARCH_PROVIDER = 'auto'
# Politeness and cost budgets per run (seconds between requests to one host, then counts).
SEO_OFFPAGE_HOST_DELAY = 1.0
SEO_OFFPAGE_MAX_SEARCH_QUERIES = 20
SEO_OFFPAGE_MAX_PAGE_FETCHES = 60
SEO_OFFPAGE_MAX_LINK_CHECKS = 120
SEO_OFFPAGE_MAX_PROSPECTS_PER_STRATEGY = 25
SEO_OFFPAGE_MAX_OUTREACH_DRAFTS = 10
SEO_OFFPAGE_MAX_COMPETITORS = 5
# Page cache folder and lifetime in days.
SEO_OFFPAGE_CACHE_DIR = '.cache/offpage'
SEO_OFFPAGE_CACHE_TTL_DAYS = 3.0
# Comma-separated strategy names. None = all nine.
SEO_OFFPAGE_STRATEGIES = None
# Scoring heuristics (not Google ranking factors): JSON weights (None = DEFAULT_SCORE_WEIGHTS in
# off_page_seo/off_page_seo_settings.py), ready and minimum scores.
SEO_OFFPAGE_SCORE_WEIGHTS = None
SEO_OFFPAGE_READY_SCORE = 55.0
SEO_OFFPAGE_MIN_SCORE = 30.0
# Outreach drafts: model drafts (off = templates only, no model calls); forced starting tier (None = the agent's own
# tier), attempts, token cap, reasoning effort on the mid tier.
SEO_OFFPAGE_LLM_OUTREACH = True
SEO_OFFPAGE_TIER = None
SEO_OFFPAGE_ATTEMPTS = 3
SEO_OFFPAGE_MAX_TOKENS = 4000
SEO_OFFPAGE_REASONING_EFFORT = 'low'
# Compliance: follow-ups per message, days before a follow-up, days before contacting a domain again.
SEO_OFFPAGE_FOLLOW_UP_LIMIT = 1
SEO_OFFPAGE_FOLLOW_UP_DAYS = 7
SEO_OFFPAGE_DOMAIN_COOLDOWN_DAYS = 90
# Also use personal (named) email addresses; you then own the legal basis and opt-out handling.
SEO_OFFPAGE_ALLOW_PERSONAL_CONTACTS = False
# Ledger location. None = seo_reports/offpage/ledger.json (committed with the reports PR: with personal addresses
# set it outside the repository).
SEO_OFFPAGE_LEDGER = None
# Sender identity required by `send` (commercial email laws require a valid postal address).
SEO_OFFPAGE_SENDER_NAME = ''
SEO_OFFPAGE_SENDER_EMAIL = ''
SEO_OFFPAGE_SENDER_ORGANIZATION = ''
SEO_OFFPAGE_SENDER_POSTAL_ADDRESS = ''
# SMTP sending (local CLI only, never forwarded into the sandbox): must be switched on ('1') and needs a host; without
# it `send` writes .eml files to an outbox. The SMTP login is a credential (utils/env_config.py).
SEO_OFFPAGE_SEND_ENABLED = False
SEO_OFFPAGE_SMTP_HOST = None
SEO_OFFPAGE_SMTP_PORT = 587

# ============================ observability: agent run log and Langfuse (docs/observability-and-evals.md)
# Structured run log: every pipeline step, workflow node, tool call and model call goes to
# <run folder>/agent_run_log.jsonl (off: nothing to evaluate either).
SEO_OBSERVABILITY = True
# Id of the run. The host sets it so both container phases share one id; None = generated.
SEO_RUN_ID = None
# Folder with one sub-folder per run. None = <system temp dir>/seo_agent_runs (the sandbox container always uses
# /tmp/seo_agent_runs; the host sets it).
SEO_RUN_LOG_DIR = None
# NODE / TOOL / MODEL lines in the terminal (the file is written either way).
SEO_RUN_LOG_CONSOLE = True
# Model prompts and completions in the log (the LLM judge reads them; everything stays on this machine).
SEO_RUN_LOG_PROMPTS = True
# Longest text kept per logged value; detailed events per tool method per run (later calls are only counted).
SEO_RUN_LOG_PAYLOAD_CHARS = 2000
SEO_RUN_LOG_TOOL_CALL_LIMIT = 25
# Host only: where the run folder is copied out of the sandbox container (relative to the folder `seo-agents` was
# started in).
SEO_RUN_ARTIFACTS_DIR = 'seo_agent_runs'
# Path of a JSONL trace of model calls (tokens, cost, latency). None = no trace file.
SEO_TRACE = None
# Self-hosted Langfuse: tracing stays off until both keys (credentials) are set; this switch turns it off even then.
SEO_LANGFUSE = True
# Where Langfuse runs. LANGFUSE_BASE_URL (the name the SDK prefers) wins when set. A localhost URL is rewritten to
# host.docker.internal for the sandbox container.
LANGFUSE_HOST = 'http://localhost:3000'
LANGFUSE_BASE_URL = None
# Environment label shown in Langfuse; optional version / git hash.
LANGFUSE_TRACING_ENVIRONMENT = 'local'
LANGFUSE_RELEASE = None
# Seconds one request to Langfuse may take. LANGFUSE_TIMEOUT_SECONDS (None = not set) wins over the SDK's
# LANGFUSE_TIMEOUT.
LANGFUSE_TIMEOUT_SECONDS = None
LANGFUSE_TIMEOUT = 5

# ===================== evaluations of the run (pipeline step 8; python -m seo_agents.agent_evaluation)
# The evaluation step of the pipeline.
SEO_EVALS = True
# The LLM-judge evaluators and the improvement advisor (the deterministic evaluators cost nothing).
SEO_EVAL_LLM_JUDGE = True
# Comma-separated evaluator names: run only these. None = all.
SEO_EVAL_ONLY = None
# Copy seo_reports/ into the run folder so the run can be re-evaluated later.
SEO_EVAL_KEEP_REPORTS = False
# Judge: model tier (small | haiku | mid), items sampled per judge evaluator, lowest 1-5 score that passes, longest
# evidence text per evaluation.
SEO_EVAL_JUDGE_TIER = 'mid'
SEO_EVAL_JUDGE_SAMPLE_SIZE = 5
SEO_EVAL_JUDGE_PASS_SCORE = 4
SEO_EVAL_JUDGE_EVIDENCE_CHARS = 24000
# Budgets (a deterministic evaluator fails when the run goes over): whole run seconds, one step seconds, model cost in
# USD, model calls, failed tool calls rate, failed model calls rate, rejected model answers rate, identical tool calls
# inside one workflow node before it counts as a loop.
SEO_EVAL_MAX_RUN_SECONDS = 3600.0
SEO_EVAL_MAX_STEP_SECONDS = 1800.0
SEO_EVAL_MAX_COST_USD = 2.0
SEO_EVAL_MAX_MODEL_CALLS = 400
SEO_EVAL_MAX_TOOL_ERROR_RATE = 0.10
SEO_EVAL_MAX_MODEL_ERROR_RATE = 0.10
SEO_EVAL_MAX_REJECTION_RATE = 0.30
SEO_EVAL_MAX_REPEATED_TOOL_CALLS = 5

# ================================================================ models (OpenRouter; tiers in shared/config/llm_model_settings.py)
OPENROUTER_BASE_URL = 'https://openrouter.ai/api/v1'
# Model of the default tier (legacy extractor agents), also the small tier when OPENROUTER_SMALL_MODEL is None.
OPENROUTER_MODEL = 'deepseek/deepseek-v4.1-flash'
OPENROUTER_SMALL_MODEL = None
# Haiku-class tier between small and mid (first escalation of some gap workers and skill writers).
OPENROUTER_HAIKU_MODEL = 'anthropic/claude-haiku-5.5'
OPENROUTER_MID_MODEL = 'anthropic/claude-sonnet-5.5'
# Offline only (skill authoring, eval labelling); refused unless SEO_ALLOW_LARGE is on.
OPENROUTER_LARGE_MODEL = 'anthropic/claude-opus-5.5'
SEO_ALLOW_LARGE = False
# Combined reasoning + output limit per model response.
OPENROUTER_MAX_TOKENS = 32768
# Global reasoning effort ('default' keeps provider defaults). Flash runs best with 'none'; a weak effort (none,
# minimal) is never applied to the mid / large tiers or an escalation.
OPENROUTER_REASONING_EFFORT = 'none'
# Per-tier reasoning effort; wins over the global one. None = not set.
OPENROUTER_DEFAULT_REASONING_EFFORT = None
OPENROUTER_SMALL_REASONING_EFFORT = None
OPENROUTER_HAIKU_REASONING_EFFORT = None
OPENROUTER_MID_REASONING_EFFORT = None
OPENROUTER_LARGE_REASONING_EFFORT = None
# Price table for cost logs, JSON {"model": [usd_per_mtok_in, usd_per_mtok_out]}. None = PRICES in
# shared/config/llm_model_settings.py.
SEO_MODEL_PRICES = None

# ================================================================ development knobs (not needed for normal runs)
# Opt-in resume of the site-model graph: path of a SQLite checkpoint file (needs langgraph-checkpoint-sqlite), and the
# thread id (None = the repository path).
SEO_CHECKPOINT = None
SEO_CHECKPOINT_THREAD = None
# Exploration folder the site model reads. None = <output folder>/../exploration.
SEO_EXPLORATION_DIR = None
# Repository id used in gap-worker cache keys when the snapshot has none.
SEO_REPO_ID = None

# Every name above, in order. Computed here, before the reader helpers, so only the settings are listed.
SETTING_NAMES = tuple(name for name in dict(globals()) if name.isupper() and not name.startswith('_'))

SWITCH_OFF_WORDS = frozenset({'0', 'false', 'no', 'off'})
SWITCH_OFF_VALUES_WHERE_EMPTY_MEANS_OFF = frozenset({'0', '', 'false', 'False'})


def setting_default(name):
    """The value configured above for `name`, ignoring the environment. KeyError for a name that is not a setting."""
    if name not in SETTING_NAMES:
        raise KeyError('unknown setting ' + repr(name) + ' (add it to seo_agents/utils/config.py)')
    return globals()[name]


def setting_is_overridden(name, environment=None):
    """True when the environment sets `name`, even to an empty value."""
    setting_default(name)
    return name in (os.environ if environment is None else environment)


def setting_as_text(value):
    """How a configured value reads as an environment value: True -> '1', False -> '0', None -> None, else str()."""
    if value is None:
        return None
    if isinstance(value, bool):
        return '1' if value else '0'
    return str(value)


def setting_text(name, *, empty_means_default=False, environment=None):
    """The environment override of `name` as written, else the configured value as text (None when it is None).
    An empty override is returned as '' unless empty_means_default=True."""
    default = setting_as_text(setting_default(name))
    value = (os.environ if environment is None else environment).get(name)
    if value is None or (empty_means_default and value == ''):
        return default
    return value


def setting_int(name, *, empty_means_default=False, environment=None):
    """int(setting_text(name)); None when the configured value is None and nothing overrides it. ValueError for an
    override that is not a whole number (an empty one included, unless empty_means_default=True)."""
    text = setting_text(name, empty_means_default=empty_means_default, environment=environment)
    return None if text is None else int(text)


def setting_float(name, *, empty_means_default=False, environment=None):
    """float(setting_text(name)); None when the configured value is None and nothing overrides it."""
    text = setting_text(name, empty_means_default=empty_means_default, environment=environment)
    return None if text is None else float(text)


def setting_flag(name, *, environment=None):
    """On / off switch: False for 0, false, no, off (any case, surrounding spaces ignored), True for anything else.
    Unset or empty (blank) -> the configured value (None counts as off)."""
    value = (os.environ if environment is None else environment).get(name)
    if value is None or value.strip() == '':
        value = setting_as_text(setting_default(name)) or '0'
    return value.strip().lower() not in SWITCH_OFF_WORDS


def setting_flag_where_empty_means_off(name, *, environment=None):
    """On / off switch where an EMPTY value is off: False for '0', '', 'false', 'False', True for anything else.
    Unset -> the configured value read the same way."""
    value = setting_text(name, environment=environment)
    return (value or '') not in SWITCH_OFF_VALUES_WHERE_EMPTY_MEANS_OFF
