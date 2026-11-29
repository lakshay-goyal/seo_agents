"""LangfuseTraceSinkFactory: the Langfuse sink of one run, or None when the run is not traced in Langfuse.

    create(run_id, run_name, attributes=None) -> LangfuseTraceSink | None

None means "log to the run folder only", for any of these reasons:
    - LANGFUSE_PUBLIC_KEY / LANGFUSE_SECRET_KEY are not set, or SEO_LANGFUSE=0      (silent: Langfuse is optional)
    - the `langfuse` package cannot be imported                                     (one terminal line)
    - the Langfuse server does not answer or rejects the keys                       (one terminal line)

agent_observability/agent_run_observability.py calls create() once when a run starts and adds the sink to the
AgentRunLogger next to the JSONL file sink.
"""

from seo_agents.external_service_clients.langfuse_tracing.langfuse_client_factory import LangfuseClientFactory
from seo_agents.external_service_clients.langfuse_tracing.langfuse_settings import LangfuseSettings
from seo_agents.external_service_clients.langfuse_tracing.langfuse_trace_sink import LangfuseTraceSink
from seo_agents.shared.errors.error_reporting import describe_error
from seo_agents.shared.workflow_support.step_logger import write_line


class LangfuseTraceSinkFactory:
    """Builds the LangfuseTraceSink of a run when Langfuse is configured and reachable."""

    def __init__(self, settings=None, client_factory=None):
        self.settings = settings or LangfuseSettings.from_environment()
        self.client_factory = client_factory or LangfuseClientFactory(self.settings)

    def create(self, run_id, run_name, attributes=None):
        """The sink that mirrors run `run_id` as one Langfuse trace, or None (see the module docstring). Never raises."""
        if not self.settings.is_configured:
            return None
        try:
            client = self.client_factory.create_reachable()
            if client is None:
                return None
            sink = LangfuseTraceSink(client, run_id, run_name, attributes)
        except Exception as error:  # noqa: BLE001 - tracing is an optional extra; the agent runs without it
            write_line('WARNING: the Langfuse trace of this run could not be started (' + describe_error(error, 200)
                       + '); the run log on disk is unaffected.')
            return None
        write_line('Langfuse: tracing this run as trace ' + sink.trace_id + ' at ' + self.settings.host)
        return sink
