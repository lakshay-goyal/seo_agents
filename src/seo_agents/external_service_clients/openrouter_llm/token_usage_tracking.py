"""Per-call token usage, cache reads/writes and cost: a TokenUsageLedger (one per process) plus an optional JSONL trace
(SEO_TRACE).

Settings (utils/config.py; an environment variable of the same name overrides each):
  SEO_TRACE           path of a JSONL trace file (one line per model call; no prompt or completion text)
  SEO_MODEL_PRICES    optional JSON {model: [usd_in, usd_out(, usd_cache_read_multiplier)]} per Mtok
"""

from __future__ import annotations

from contextlib import contextmanager
import copy
import json
import threading
import time

from seo_agents.shared.config.llm_model_settings import CACHE_MULTIPLIERS, PRICES
from seo_agents.shared.workflow_support.step_logger import log
from seo_agents.utils.config import setting_text

TRACE_FILE_LOCK = threading.Lock()   # one writer at a time appends to the SEO_TRACE file


def _empty_usage():
    return {'calls': 0, 'input_tokens': 0, 'output_tokens': 0, 'cached_input_tokens': 0, 'cache_write_tokens': 0,
            'cost_usd': 0.0, 'by_model': {}}


def _rounded_usage_summary(usage):
    """Copy of the usage totals with cost rounded to 6 places and the cache hit rate added."""
    summary = copy.deepcopy(usage)
    summary['cost_usd'] = round(summary['cost_usd'], 6)
    summary['cache_hit_rate'] = round(summary['cached_input_tokens'] / summary['input_tokens'], 3) if summary['input_tokens'] else None
    return summary


class TokenUsageLedger:
    """Thread-safe running totals of model calls (tokens, cache reads/writes, cost), overall and per model."""

    def __init__(self):
        self.lock = threading.Lock()
        self.totals = _empty_usage()

    def add_call(self, model, input_tokens, output_tokens, cached, written, cost):
        with self.lock:
            totals = self.totals
            totals['calls'] += 1
            totals['input_tokens'] += input_tokens
            totals['output_tokens'] += output_tokens
            totals['cached_input_tokens'] += cached
            totals['cache_write_tokens'] += written
            if cost:
                totals['cost_usd'] = round(totals['cost_usd'] + cost, 6)
            row = totals['by_model'].setdefault(model, {'calls': 0, 'input_tokens': 0, 'output_tokens': 0, 'cost_usd': 0.0})
            row['calls'] += 1
            row['input_tokens'] += input_tokens
            row['output_tokens'] += output_tokens
            if cost:
                row['cost_usd'] = round(row.get('cost_usd', 0.0) + cost, 6)

    def summary(self):
        with self.lock:
            return _rounded_usage_summary(self.totals)

    def reset(self):
        with self.lock:
            self.totals.clear()
            self.totals.update(_empty_usage())


PROCESS_USAGE_LEDGER = TokenUsageLedger()   # the process-wide tally every model call adds to


def price(model):
    custom = setting_text('SEO_MODEL_PRICES')
    if custom:
        try:
            table = json.loads(custom)
            if model in table:
                return tuple(table[model])
        except (ValueError, TypeError):
            pass
    return PRICES.get(model)


def cache_multipliers(model, rate=None):
    if rate and len(rate) >= 3:
        return float(rate[2]), (float(rate[3]) if len(rate) >= 4 else 1.0)
    for prefix, multipliers in CACHE_MULTIPLIERS.items():
        if str(model or '').startswith(prefix):
            return multipliers
    return 1.0, 1.0


def call_cost(model, input_tokens, output_tokens, cached=0, written=0):
    rate = price(model)
    if not rate:
        return None
    read_x, write_x = cache_multipliers(model, rate)
    plain = max(0, input_tokens - cached - written)
    return (plain * rate[0] + cached * rate[0] * read_x + written * rate[0] * write_x + output_tokens * rate[1]) / 1e6


def record_usage(model, tier, label, usage, seconds=None, finish_reason=None, ledger=None):
    """Aggregate usage (into `ledger`, default the process-wide one) and append one JSONL trace line (no prompt or
    completion text)."""
    input_tokens = int(usage.get('input_tokens') or 0)
    output_tokens = int(usage.get('output_tokens') or 0)
    details = usage.get('input_token_details') or {}
    cached = int(details.get('cache_read') or 0)
    written = int(details.get('cache_creation') or details.get('cache_write') or 0)
    cost = call_cost(model, input_tokens, output_tokens, cached, written)
    (ledger or PROCESS_USAGE_LEDGER).add_call(model, input_tokens, output_tokens, cached, written, cost)
    line = {'ts': round(time.time(), 3), 'model': model, 'tier': tier, 'label': label, 'input_tokens': input_tokens,
            'output_tokens': output_tokens, 'cached_input_tokens': cached, 'cache_write_tokens': written,
            'cache_hit_rate': round(cached / input_tokens, 3) if input_tokens else None,
            'cost_usd': round(cost, 6) if cost is not None else None, 'seconds': seconds, 'finish_reason': finish_reason}
    log('model call: ' + json.dumps({k: v for k, v in line.items() if k != 'ts'}))
    path = setting_text('SEO_TRACE')
    if path:
        with TRACE_FILE_LOCK, open(path, 'a', encoding='utf-8') as stream:
            stream.write(json.dumps(line) + '\n')
    return line


def usage_summary():
    """The process-wide usage totals so far."""
    return PROCESS_USAGE_LEDGER.summary()


def reset_usage():
    """Start a fresh process-wide tally (call at the start of each run)."""
    PROCESS_USAGE_LEDGER.reset()


def usage_since(before):
    """Usage recorded after `before` (a usage_summary() snapshot): per-run scoping without a reset."""
    now = usage_summary()
    delta = _empty_usage()
    for key in ('calls', 'input_tokens', 'output_tokens', 'cached_input_tokens', 'cache_write_tokens'):
        delta[key] = now.get(key, 0) - (before or {}).get(key, 0)
    delta['cost_usd'] = round(now['cost_usd'] - (before or {}).get('cost_usd', 0.0), 6)
    for model, row in now['by_model'].items():
        old = ((before or {}).get('by_model') or {}).get(model, {})
        diff = {k: round(row.get(k, 0) - old.get(k, 0), 6) for k in ('calls', 'input_tokens', 'output_tokens', 'cost_usd')}
        if diff['calls']:
            delta['by_model'][model] = diff
    return _rounded_usage_summary(delta)


@contextmanager
def usage_scope():
    """`with usage_scope() as scope: ...; scope['usage']` -> usage for this block only."""
    holder = {'before': usage_summary(), 'usage': None}
    try:
        yield holder
    finally:
        holder['usage'] = usage_since(holder['before'])


try:
    from langchain_core.callbacks import BaseCallbackHandler
except ImportError:  # pragma: no cover
    BaseCallbackHandler = object


class UsageTracker(BaseCallbackHandler):
    """LangChain callback: per-call tokens, cache reads/writes, cost and latency."""

    def __init__(self, model, tier, label):
        self.model, self.tier, self.label = model, tier, label
        self.started = {}

    def on_chat_model_start(self, serialized, messages, *, run_id, **kwargs):
        self.started[run_id] = time.perf_counter()

    def on_llm_end(self, response, *, run_id, **kwargs):
        seconds = round(time.perf_counter() - self.started.pop(run_id, time.perf_counter()), 3)
        for generations in response.generations:
            for generation in generations:
                message = getattr(generation, 'message', None)
                usage = getattr(message, 'usage_metadata', None) or {}
                finish = (getattr(message, 'response_metadata', None) or {}).get('finish_reason')
                record_usage(self.model, self.tier, self.label, usage, seconds, finish)
