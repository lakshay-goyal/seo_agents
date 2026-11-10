"""ModelCallEventRecorder: write every model call to the agent run log as a 'model_call' span.

It is a LangChain callback handler. ChatModelFactory attaches one to every chat model it creates (next to the
UsageTracker), so no call site changes:

    the model is about to be called   on_chat_model_start -> logger.start_span(SpanKind.MODEL_CALL, label or model,
                                                               input=[{'role': 'system', 'content': ...}, ...])
    the model answered                on_llm_end   -> logger.finish_span(..., output=<completion text>,
                                                               attributes={input_tokens, output_tokens,
                                                               cached_input_tokens, cost_usd, finish_reason})
    the call failed                   on_llm_error -> logger.finish_span(..., status='error', error='<Type>: <message>')

LangChain gives each call a `run_id`; the open span is kept under that id between the two callbacks (a model object
is shared by threads, so the dictionary is guarded by a lock).

Prompts and completions are logged unless SEO_RUN_LOG_PROMPTS=0 (ObservabilitySettings.log_prompts); tokens, cost
and duration are always logged. When no run is configured the process-wide logger is disabled and nothing happens.
LangChain catches an exception raised by a callback handler, so a logging failure never fails the model call.

    ModelCallEventRecorder(model, tier, label, log_prompts=None)
    messages_as_roles_and_contents(message_batches)   LangChain messages -> [{'role', 'content'}]
    completion_of(message)                            the answer text (plus the tool calls the model asked for)
"""

import threading

from langchain_core.callbacks import BaseCallbackHandler

from seo_agents.external_service_clients.openrouter_llm.model_reply_json_parsing import content_text
from seo_agents.external_service_clients.openrouter_llm.token_usage_tracking import call_cost
from seo_agents.shared.errors.error_reporting import describe_error
from seo_agents.shared.observability.agent_run_event import STATUS_ERROR, SpanKind
from seo_agents.shared.observability.agent_run_logger import get_agent_run_logger
from seo_agents.shared.observability.observability_settings import ObservabilitySettings

ERROR_TEXT_CHARS = 500


def messages_as_roles_and_contents(message_batches):
    """[[SystemMessage, HumanMessage, ...]] -> [{'role': 'system', 'content': '...'}, {'role': 'human', ...}].
    Content given as parts ([{'type': 'text', 'text': ...}]) is joined into one string."""
    return [{'role': getattr(message, 'type', None) or type(message).__name__,
             'content': content_text(getattr(message, 'content', ''))}
            for batch in message_batches for message in batch]


def completion_of(message):
    """The completion as it is logged: the answer text, or {'text', 'tool_calls'} when the model asked for tools."""
    text = content_text(getattr(message, 'content', ''))
    tool_calls = getattr(message, 'tool_calls', None) or []
    if not tool_calls:
        return text
    return {'text': text, 'tool_calls': [{'name': call.get('name'), 'args': call.get('args')} for call in tool_calls]}


class ModelCallEventRecorder(BaseCallbackHandler):
    """One per created chat model, like UsageTracker: `ModelCallEventRecorder(model, tier, label)`."""

    def __init__(self, model, tier, label, log_prompts=None):
        """model / tier / label: what the span is named and tagged with (label 'onpage:page-plan', else the model
        name); log_prompts: keep prompts and completions in the log (default: SEO_RUN_LOG_PROMPTS, read once here)."""
        self.model, self.tier, self.label = model, tier, label
        self.log_prompts = ObservabilitySettings.from_environment().log_prompts if log_prompts is None else log_prompts
        self.open_calls = {}    # LangChain run_id -> (logger, span handle) of a call that has not ended yet
        self.lock = threading.Lock()

    # ------------------------------------------------------------------ LangChain callbacks
    def on_chat_model_start(self, serialized, messages, *, run_id, **kwargs):
        logger = get_agent_run_logger()
        if not logger.enabled:
            return
        handle = logger.start_span(SpanKind.MODEL_CALL, self.label or self.model,
                                   input=messages_as_roles_and_contents(messages) if self.log_prompts else None,
                                   attributes={'model': self.model, 'tier': self.tier, 'label': self.label})
        with self.lock:
            self.open_calls[run_id] = (logger, handle)

    def on_llm_end(self, response, *, run_id, **kwargs):
        logger, handle = self.take_open_call(run_id)
        if handle is None:
            return
        message = self.first_message(response)
        logger.finish_span(handle, output=completion_of(message) if self.log_prompts and message is not None else None,
                           attributes=self.usage_attributes(message))

    def on_llm_error(self, error, *, run_id, **kwargs):
        logger, handle = self.take_open_call(run_id)
        if handle is None:
            return
        logger.finish_span(handle, status=STATUS_ERROR, error=describe_error(error, ERROR_TEXT_CHARS))

    # ------------------------------------------------------------------ helpers
    def take_open_call(self, run_id):
        """(logger, span handle) stored by on_chat_model_start, or (None, None) when the call was not logged."""
        with self.lock:
            return self.open_calls.pop(run_id, (None, None))

    @staticmethod
    def first_message(response):
        """The AIMessage of the first generation of an LLMResult (the agent asks for one completion per call)."""
        for generations in response.generations:
            for generation in generations:
                return getattr(generation, 'message', None)
        return None

    def usage_attributes(self, message):
        """Token counts, cost and finish reason of one answer, read the same way UsageTracker reads them."""
        usage = getattr(message, 'usage_metadata', None) or {}
        details = usage.get('input_token_details') or {}
        input_tokens = int(usage.get('input_tokens') or 0)
        output_tokens = int(usage.get('output_tokens') or 0)
        cached = int(details.get('cache_read') or 0)
        written = int(details.get('cache_creation') or details.get('cache_write') or 0)
        cost = call_cost(self.model, input_tokens, output_tokens, cached, written)
        attributes = {'input_tokens': input_tokens, 'output_tokens': output_tokens, 'cached_input_tokens': cached,
                      'cost_usd': None if cost is None else round(cost, 6),
                      'finish_reason': (getattr(message, 'response_metadata', None) or {}).get('finish_reason')}
        # An unknown price or a missing finish reason is left out instead of being logged as null.
        return {name: value for name, value in attributes.items() if value is not None}
