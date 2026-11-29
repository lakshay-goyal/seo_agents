"""Which model tier every agent uses. Change a value here to move an agent to a cheaper or stronger tier.

Tiers (the model of each tier is a setting in utils/config.py; an environment variable of the same name overrides it):

    default : OPENROUTER_MODEL          (legacy extractor agents; also the small tier when OPENROUTER_SMALL_MODEL is unset)
    small   : OPENROUTER_SMALL_MODEL    closed-set choices over a small packet
    haiku   : OPENROUTER_HAIKU_MODEL    short multi-hop reading (first escalation of some gap workers)
    mid     : OPENROUTER_MID_MODEL      long coupled output (on-page page plan) and escalation after two validation failures
    large   : OPENROUTER_LARGE_MODEL    offline only (skill authoring, eval labelling); refused unless SEO_ALLOW_LARGE=1

`AGENT_MODELS` assigns a starting tier (and optional escalation ladder, temperature, self-consistency votes) to every
agent that calls a model. Agents without an entry here never call a model (they are deterministic code).

The one exception is the evaluation judge (agent_evaluation/llm_judge): it grades the agent, it is not part of it. Every
judge rubric runs on ONE tier, EvaluationSettings.judge_tier (SEO_EVAL_JUDGE_TIER, default mid), at temperature 0, so it
has no AGENT_MODELS entries (a second table would be a second place to change the judge model).
"""

from __future__ import annotations

from seo_agents.shared.config.agent_model_settings import AgentModelSettings
from seo_agents.utils import config

# ---------------------------------------------------------------- tier -> model
# The configured model of the default tier (OPENROUTER_MODEL in utils/config.py, without an environment override).
DEFAULT_OPENROUTER_MODEL = config.OPENROUTER_MODEL

MODEL_TIERS = ('small', 'haiku', 'mid', 'large')
# Tiers a skill's `tier:` frontmatter may start on (keyword + on-page writers); anything else starts on 'mid'.
SKILL_STARTING_TIERS = ('small', 'haiku', 'mid')
# The setting (utils/config.py) that holds each tier's model; a setting that is None falls back to OPENROUTER_MODEL.
TIER_MODEL_SETTING = {
    'small': 'OPENROUTER_SMALL_MODEL',
    'haiku': 'OPENROUTER_HAIKU_MODEL',
    'mid': 'OPENROUTER_MID_MODEL',
    'large': 'OPENROUTER_LARGE_MODEL',
}

DEFAULT_TIMEOUT_SECONDS = 90
DEFAULT_TRANSPORT_RETRIES = 2

# ---------------------------------------------------------------- reasoning effort
REASONING_EFFORTS = {'default', 'none', 'minimal', 'low', 'medium', 'high', 'xhigh', 'max'}
WEAK_REASONING_EFFORTS = {'none', 'minimal'}  # never applied to mid/large tiers or escalations

# ---------------------------------------------------------------- pricing (cost accounting only)
# Rough public list prices (USD per million tokens, input/output); SEO_MODEL_PRICES (utils/config.py) overrides.
PRICES = {
    'deepseek/deepseek-v4.1-flash': (0.10, 0.40),
    'anthropic/claude-haiku-5.5': (1.0, 5.0),
    'anthropic/claude-sonnet-5.5': (3.0, 15.0),
    'anthropic/claude-opus-5.5': (5.0, 25.0),
}
# Provider cache pricing as multipliers of the input price: (read, write).
CACHE_MULTIPLIERS = {'anthropic/': (0.1, 1.25), 'openai/': (0.5, 1.0), 'google/': (0.25, 1.0), 'deepseek/': (0.1, 1.0)}
CACHEABLE_PREFIXES = ('anthropic/', 'google/')  # providers that need explicit cache_control breakpoints


# ---------------------------------------------------------------- per-agent model settings (AgentModelSettings)
AGENT_MODELS = {
    # Legacy LLM category extractors (codebase_exploration/deprecated_llm_category_extractors): one agent per category.
    'legacy_extractor': AgentModelSettings(tier='default'),

    # Gap workers (codebase_exploration/llm_gap_resolution): one validated small-model task per attribution gap.
    'gap_worker.attribute-value': AgentModelSettings(tier='small'),
    'gap_worker.explain-computed': AgentModelSettings(tier='small', ladder=('small', 'haiku', 'mid')),
    'gap_worker.topic-intent': AgentModelSettings(tier='small', votes=3),
    'gap_worker.eeat-classify': AgentModelSettings(tier='small', votes=3),
    'gap_worker.enumerate-instances': AgentModelSettings(tier='small'),
    'gap_worker.route-adapter': AgentModelSettings(tier='small', ladder=('small', 'haiku', 'mid')),

    # On-page content writer (seo_optimization/on_page_seo_checks): the four checklist items that call a model.
    'onpage.search-intent': AgentModelSettings(tier='small', temperature=0),
    'onpage.page-plan': AgentModelSettings(tier='mid', temperature=0.3),
    'onpage.media-links': AgentModelSettings(tier='small', temperature=0),
    'onpage.eeat-aeo-advice': AgentModelSettings(tier='small', temperature=0),

    # On-page content studio (seo_optimization/new_article_generation): new blog articles researched against ranking competitors.
    'onpage.article-planner': AgentModelSettings(tier='mid', temperature=0.3),
    'onpage.article-writer': AgentModelSettings(tier='mid', temperature=0.5),

    # Keyword research generator (keyword_research/generation): business profile once per site, ideation per page.
    'keyword_research.business-profile': AgentModelSettings(tier='small', ladder=('small', 'haiku', 'mid'), temperature=0),
    'keyword_research.keyword-ideation': AgentModelSettings(tier='mid', temperature=0.4),

    # Off-page outreach drafts (off_page_seo/outreach_preparation): one short personalised draft per qualified prospect.
    'offpage.outreach-draft': AgentModelSettings(tier='small', ladder=('small', 'haiku', 'mid'), temperature=0.3),
}

# Output-token caps. The writers' caps and mid-tier reasoning efforts are settings in utils/config.py:
# SEO_ONPAGE_MAX_TOKENS, SEO_ARTICLE_MAX_TOKENS, SEO_KEYWORD_MAX_TOKENS, SEO_OFFPAGE_MAX_TOKENS and
# SEO_ONPAGE_REASONING_EFFORT, SEO_KEYWORD_REASONING_EFFORT, SEO_OFFPAGE_REASONING_EFFORT.
GAP_WORKER_MAX_TOKENS_BY_TIER = {'small': 1500}  # every other tier: GAP_WORKER_MAX_TOKENS
GAP_WORKER_MAX_TOKENS = 6000
EVAL_JUDGE_MAX_TOKENS = 8000                      # reasoning + output of one judge verdict / improvement plan
EVAL_JUDGE_MID_REASONING_EFFORT = 'low'           # mid endpoints reject 'none'; other tiers use the tier default


def agent_model(agent):
    """AgentModelSettings for an agent key such as 'gap_worker.topic-intent' or 'onpage.page-plan' (None if unknown)."""
    return AGENT_MODELS.get(agent)


def skill_model_meta(agent):
    """Frontmatter-style model keys for an agent ({} when the agent calls no model)."""
    settings = AGENT_MODELS.get(agent)
    return settings.as_skill_meta() if settings else {}


def gap_worker_max_tokens(tier):
    return GAP_WORKER_MAX_TOKENS_BY_TIER.get(tier, GAP_WORKER_MAX_TOKENS)
