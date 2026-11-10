"""Provider error classification and transport retries (auth errors abort, transport errors back off).

classify_error() runs ERROR_CLASSIFICATION_RULES_IN_PRIORITY_ORDER (the first matching rule decides auth / transport /
not a provider failure); call_with_backoff() retries transport errors and aborts on auth errors. Every auth or
transport failure it sees is also added to the agent run log as a 'provider_error' point.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from functools import cached_property
import time

from seo_agents.shared.errors.error_reporting import describe_error
from seo_agents.shared.observability.agent_run_event import PointKind
from seo_agents.shared.observability.agent_run_logger import get_agent_run_logger
from seo_agents.shared.workflow_support.ordered_rule_chain import first_matching_rule

DEFAULT_PROVIDER_LABEL = 'openrouter'


class ModelCallError(RuntimeError):
    pass


class AuthError(ModelCallError):
    """401/402/403 or exhausted credits: retrying cannot help; abort the run."""


class TransportError(ModelCallError):
    """Timeouts, connection failures, 408/409/429/5xx: retry with backoff, never as a validation retry."""


def _status(exc):
    for attribute in ('status_code', 'status', 'http_status'):
        value = getattr(exc, attribute, None)
        if isinstance(value, int):
            return value
    response = getattr(exc, 'response', None)
    value = getattr(response, 'status_code', None)
    return value if isinstance(value, int) else None


class ProviderErrorFacts:
    """What the classification rules read from one exception: the exception, its HTTP status and its lowercased
    '<TypeName> <message>' text. status and text are computed on first use (in rule order), like the old if-chain."""

    def __init__(self, exc):
        self.exc = exc

    @cached_property
    def status(self):
        return _status(self.exc)

    @cached_property
    def text(self):
        return (type(self.exc).__name__ + ' ' + str(self.exc)).lower()


@dataclass(frozen=True)
class ErrorClassificationRule:
    """One rule: matches(facts) -> truthy when the error is of `kind` ('auth' | 'transport' | None)."""

    name: str
    kind: str | None
    matches: Callable[[ProviderErrorFacts], object]


AUTH_ERROR_TEXTS = ('insufficient credits', 'invalid api key', 'authenticationerror', 'permissiondenied', 'no auth credentials',
                    'api key not set', 'openrouter_api_key not set')
TRANSPORT_ERROR_TEXTS = ('timeout', 'timed out', 'connection', 'apiconnectionerror', 'ratelimit', 'rate limit',
                         'temporarily unavailable', 'overloaded', 'remotedisconnected', 'bad gateway')

ERROR_CLASSIFICATION_RULES_IN_PRIORITY_ORDER = (
    ErrorClassificationRule('already an AuthError', 'auth', matches=lambda facts: isinstance(facts.exc, AuthError)),
    ErrorClassificationRule('already a TransportError', 'transport', matches=lambda facts: isinstance(facts.exc, TransportError)),
    # parse/validation problems are answer quality, not provider failures
    ErrorClassificationRule('parse or validation error (no HTTP status)', None,
                            matches=lambda facts: facts.status is None and isinstance(facts.exc, (ValueError, KeyError, TypeError))),
    ErrorClassificationRule('an auth message or 401/402/403', 'auth',
                            matches=lambda facts: any(s in facts.text for s in AUTH_ERROR_TEXTS) or facts.status in {401, 402, 403}),
    ErrorClassificationRule('408/409/425/429 or 5xx', 'transport',
                            matches=lambda facts: facts.status in {408, 409, 425, 429} or (isinstance(facts.status, int) and facts.status >= 500)),
    ErrorClassificationRule('a transport message', 'transport', matches=lambda facts: any(s in facts.text for s in TRANSPORT_ERROR_TEXTS)),
    ErrorClassificationRule('TimeoutError / ConnectionError', 'transport',
                            matches=lambda facts: isinstance(facts.exc, (TimeoutError, ConnectionError))),
)


def classify_error(exc):
    """'auth' | 'transport' | None (not a provider failure: treat as an invalid answer).
    ERROR_CLASSIFICATION_RULES_IN_PRIORITY_ORDER: the first matching rule names the kind; no match -> None."""
    rule = first_matching_rule(ERROR_CLASSIFICATION_RULES_IN_PRIORITY_ORDER, ProviderErrorFacts(exc))
    return rule.kind if rule else None


def record_provider_error(label, kind, attempt, error):
    """Add a 'provider_error' point to the agent run log (a no-op when no run is being logged)."""
    get_agent_run_logger().point(PointKind.PROVIDER_ERROR, label, message=describe_error(error, 300),
                                 attributes={'error_kind': kind, 'attempt': attempt})


def call_with_backoff(fn, *, attempts=3, base_delay=1.0, sleep=time.sleep, label=DEFAULT_PROVIDER_LABEL):
    """Run fn(); transport errors retry with exponential backoff, auth errors raise AuthError at once.
    label: the provider or model label the failures are logged under in the agent run log."""
    for attempt in range(attempts):
        try:
            return fn()
        except Exception as error:  # noqa: BLE001 - classified below
            kind = classify_error(error)
            if kind is not None:
                record_provider_error(label, kind, attempt + 1, error)
            if kind == 'auth':
                raise AuthError(str(error)[:300]) from error
            if kind != 'transport':
                raise
            if attempt == attempts - 1:
                raise TransportError(str(error)[:300]) from error
            sleep(base_delay * (2 ** attempt))
    raise TransportError('unreachable')  # pragma: no cover
