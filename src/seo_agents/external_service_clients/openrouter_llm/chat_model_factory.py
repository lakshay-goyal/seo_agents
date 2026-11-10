"""Build a LangChain chat model for a tier (OpenRouter, OpenAI-compatible) with usage tracking and run-log
recording attached (two LangChain callbacks: UsageTracker and ModelCallEventRecorder).

Environment:
  OPENROUTER_API_KEY, OPENROUTER_BASE_URL, OPENROUTER_MAX_TOKENS
  OPENROUTER_MODEL / OPENROUTER_<TIER>_MODEL          model per tier (defaults in shared/config/llm_model_settings.py)
  OPENROUTER_REASONING_EFFORT                         global effort; never forces none/minimal on mid/large/escalation
  OPENROUTER_<TIER>_REASONING_EFFORT                  per-tier effort (SMALL, HAIKU, MID, LARGE, DEFAULT)
"""

from __future__ import annotations

import os

from seo_agents.shared.config.llm_model_settings import (DEFAULT_MAX_TOKENS, DEFAULT_TIMEOUT_SECONDS, DEFAULT_TRANSPORT_RETRIES,
                                   OPENROUTER_BASE_URL)
from seo_agents.external_service_clients.openrouter_llm.model_call_event_recorder import ModelCallEventRecorder
from seo_agents.external_service_clients.openrouter_llm.model_tier_selection import model_for_tier, reasoning_effort_for
from seo_agents.external_service_clients.openrouter_llm.token_usage_tracking import UsageTracker
from seo_agents.shared.precondition_verifiers.environment_verifier import EnvironmentVerifier


class ChatModelFactory:
    """`ChatModelFactory().create('mid', label='onpage:page-plan')` -> a ready ChatOpenAI client."""

    def __init__(self, verifier=None, usage_tracker_factory=None, model_call_event_recorder_factory=None):
        """verifier: OPENROUTER_API_KEY / OPENROUTER_MAX_TOKENS checks (EnvironmentVerifier, stateless: it reads
        os.environ at call time, so one instance serves every create()); usage_tracker_factory(model, tier, label):
        the callback that records token usage (UsageTracker), built anew for every model;
        model_call_event_recorder_factory(model, tier, label): the callback that writes each call to the agent run
        log as a 'model_call' span (ModelCallEventRecorder), also built anew for every model."""
        self.verifier = verifier or EnvironmentVerifier()
        self.usage_tracker_factory = usage_tracker_factory or UsageTracker
        self.model_call_event_recorder_factory = model_call_event_recorder_factory or ModelCallEventRecorder

    def create(self, tier='default', *, max_tokens=None, reasoning_effort=None, label=None, temperature=0,
               escalation=False, max_retries=DEFAULT_TRANSPORT_RETRIES, timeout=DEFAULT_TIMEOUT_SECONDS):
        # Plain RuntimeError: callers record 'RuntimeError: OPENROUTER_API_KEY not set' and classify it as 'auth'.
        api_key = self.verifier.require('OPENROUTER_API_KEY', 'OPENROUTER_API_KEY not set', error=RuntimeError)
        from langchain_openai import ChatOpenAI
        model = model_for_tier(tier)
        base_url = os.getenv('OPENROUTER_BASE_URL', OPENROUTER_BASE_URL)
        max_tokens = self.verifier.positive_int('OPENROUTER_MAX_TOKENS', DEFAULT_MAX_TOKENS, max_tokens)
        effort = reasoning_effort_for(tier, model, explicit=reasoning_effort, escalation=escalation)
        options = {} if effort == 'default' else {'extra_body': {'reasoning': {'effort': effort}}}
        return ChatOpenAI(model=model, api_key=api_key, base_url=base_url, temperature=temperature,
                          timeout=timeout, max_retries=max_retries, max_tokens=max_tokens,
                          callbacks=[self.usage_tracker_factory(model, tier, label),
                                     self.model_call_event_recorder_factory(model, tier, label)], **options)


def get_chat_model(tier='default', *, max_tokens=None, reasoning_effort=None, label=None, temperature=0, escalation=False,
                   max_retries=DEFAULT_TRANSPORT_RETRIES, timeout=DEFAULT_TIMEOUT_SECONDS):
    """Function form of `ChatModelFactory().create(...)`."""
    return ChatModelFactory().create(tier, max_tokens=max_tokens, reasoning_effort=reasoning_effort, label=label,
                                     temperature=temperature, escalation=escalation, max_retries=max_retries,
                                     timeout=timeout)
