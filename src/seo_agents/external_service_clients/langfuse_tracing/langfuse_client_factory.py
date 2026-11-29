"""LangfuseClientFactory: build the one Langfuse SDK client of this process.

    create()            the client, or None when Langfuse is not configured or the `langfuse` package cannot be
                        imported. Building the client sends nothing over the network.
    create_reachable()  the same client, after asking the server ONE question per process ("are these keys valid?").
                        None, with one terminal line saying why, when the server does not answer or rejects the keys.

Why ask before tracing: the SDK sends traces from a background thread. When Langfuse is not running (the usual case
until the owner starts its Docker containers) every batch would fail there, with an SDK error line every few seconds
and a slow flush at the end of the run. One question at the start replaces all of that with one clear line.

One client per process: the SDK keeps background threads per client, and the trace sink and the score publisher must
share them, so the client (and the answer to the question) is cached in PROCESS_LANGFUSE_CLIENTS per LangfuseSettings.

The client gets its OWN OpenTelemetry TracerProvider. Without it the SDK registers itself as the process-wide
provider, and spans made by any other OpenTelemetry-instrumented library would start flowing into Langfuse too. With
it, a Langfuse trace contains exactly the observations LangfuseTraceSink creates.

`langfuse` and `opentelemetry` are imported inside the methods, so this module loads without them.
"""

import threading

from seo_agents.external_service_clients.langfuse_tracing.langfuse_settings import LangfuseSettings
from seo_agents.shared.errors.error_reporting import describe_error
from seo_agents.shared.workflow_support.step_logger import write_line

ERROR_TEXT_LIMIT = 200


class ProcessLangfuseClients:
    """What this process already knows per LangfuseSettings: the client built for it and whether its server answered."""

    def __init__(self):
        self.lock = threading.Lock()
        self.clients = {}           # LangfuseSettings -> client, or None when it could not be built
        self.server_answers = {}    # LangfuseSettings -> True / False (asked once)

    def reset(self):
        """Forget everything (tests)."""
        with self.lock:
            self.clients.clear()
            self.server_answers.clear()


PROCESS_LANGFUSE_CLIENTS = ProcessLangfuseClients()


class LangfuseClientFactory:
    """Creates (once per process) the Langfuse client described by LangfuseSettings."""

    def __init__(self, settings=None, process_clients=None):
        self.settings = settings or LangfuseSettings.from_environment()
        self.process_clients = process_clients or PROCESS_LANGFUSE_CLIENTS

    def create(self):
        """The process's Langfuse client, or None (not configured, or the SDK is unavailable). No network call."""
        if not self.settings.is_configured:
            return None
        with self.process_clients.lock:
            if self.settings not in self.process_clients.clients:
                self.process_clients.clients[self.settings] = self.build_client()
            return self.process_clients.clients[self.settings]

    def create_reachable(self):
        """create(), but None (after one terminal line) when the server does not answer or rejects the keys."""
        client = self.create()
        if client is None:
            return None
        with self.process_clients.lock:
            if self.settings not in self.process_clients.server_answers:
                self.process_clients.server_answers[self.settings] = self.server_accepts_the_keys(client)
            return client if self.process_clients.server_answers[self.settings] else None

    def build_client(self):
        try:
            from langfuse import Langfuse
            return Langfuse(**self.client_arguments())
        except Exception as error:  # noqa: BLE001 - tracing is an optional extra; the agent runs without it
            write_line('WARNING: Langfuse is configured but its client could not be built ('
                       + describe_error(error, ERROR_TEXT_LIMIT) + '); this run is not traced in Langfuse.')
            return None

    def client_arguments(self):
        """The keyword arguments of `langfuse.Langfuse(...)` for these settings."""
        from opentelemetry.sdk.trace import TracerProvider
        return {
            'public_key': self.settings.public_key,
            'secret_key': self.settings.secret_key,
            'base_url': self.settings.host,
            'environment': self.settings.tracing_environment,
            'release': self.settings.release,
            'timeout': self.settings.timeout_seconds,
            'tracer_provider': TracerProvider(),   # private to Langfuse; see the module docstring
        }

    def server_accepts_the_keys(self, client):
        """Ask the server once whether it is there and knows these keys (the only network call this factory makes)."""
        try:
            if client.auth_check():
                return True
            reason = 'the API keys were not accepted'
        except Exception as error:  # noqa: BLE001 - connection refused, timeout, wrong keys: all mean "no tracing"
            reason = describe_error(error, ERROR_TEXT_LIMIT)
        write_line('WARNING: Langfuse at ' + self.settings.host + ' cannot be used (' + reason + '); this run is not '
                   'traced in Langfuse. Start Langfuse, fix LANGFUSE_HOST / the keys, or set SEO_LANGFUSE=0.')
        return False
