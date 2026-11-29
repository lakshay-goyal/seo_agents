"""Shared model layer used by every agent that calls a model (gap workers, legacy extractors, on-page + keyword writers).

Files, in reading order:
    model_tier_selection.py          tier -> model name, skill tier/ladder, reasoning effort (values in
                                     shared/config/llm_model_settings.py)
    chat_model_factory.py            ChatModelFactory / get_chat_model(): a ChatOpenAI client with usage tracking
                                     and run-log recording
    prompt_cache_and_json_schema.py  cache_control system messages, JSON-schema structured output binding
    model_call_retry.py              auth vs transport error classification, retry with backoff
    token_usage_tracking.py          per-call tokens / cache / cost tally and JSONL trace (SEO_TRACE)
    model_call_event_recorder.py     ModelCallEventRecorder: every model call as a 'model_call' span of the agent run
                                     log (messages, completion, tokens, cost)
    model_reply_json_parsing.py      turn a model reply into one JSON object
    validated_skill_writer.py        ValidatedSkillWriter: prompt -> JSON -> validate -> repair loop shared by the
                                     on-page ContentWriter and the keyword KeywordSkillWriter

This package re-exports the tier, factory, caching, retry and usage helpers listed in __all__.
"""

from seo_agents.shared.config.llm_model_settings import DEFAULT_OPENROUTER_MODEL, MODEL_TIERS
from seo_agents.external_service_clients.openrouter_llm.model_call_retry import AuthError, ModelCallError, TransportError, call_with_backoff, classify_error
from seo_agents.external_service_clients.openrouter_llm.chat_model_factory import ChatModelFactory, get_chat_model
from seo_agents.external_service_clients.openrouter_llm.model_tier_selection import ladder_for_skill, model_for_tier, reasoning_effort_for, tier_for_skill
from seo_agents.external_service_clients.openrouter_llm.prompt_cache_and_json_schema import (cached_system_message, json_schema_format, model_name,
                                           supports_cache_control, with_json_schema)
from seo_agents.external_service_clients.openrouter_llm.token_usage_tracking import (UsageTracker, call_cost, record_usage, reset_usage, usage_scope,
                                           usage_since, usage_summary)

__all__ = ['DEFAULT_OPENROUTER_MODEL', 'MODEL_TIERS', 'AuthError', 'ModelCallError', 'TransportError', 'call_with_backoff',
           'classify_error', 'ChatModelFactory', 'get_chat_model', 'ladder_for_skill', 'model_for_tier',
           'reasoning_effort_for', 'tier_for_skill', 'cached_system_message', 'json_schema_format', 'model_name',
           'supports_cache_control', 'with_json_schema', 'UsageTracker', 'call_cost', 'record_usage', 'reset_usage',
           'usage_scope', 'usage_since', 'usage_summary']
