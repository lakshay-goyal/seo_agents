"""Langfuse (self-hosted, on this machine): mirror the agent run log as one trace per run and publish evaluation scores.

Nothing here decides WHAT is logged: the run log (shared/observability) does. This package only copies its events to
a Langfuse server, so the same run can be browsed in the Langfuse UI. Without LANGFUSE_PUBLIC_KEY and
LANGFUSE_SECRET_KEY every factory returns None and the agent runs exactly as before.

Files, in reading order:
    langfuse_settings.py            LangfuseSettings.from_environment(): the LANGFUSE_* variables, read in one place
    langfuse_client_factory.py      LangfuseClientFactory: the one Langfuse SDK client of the process (create), and the
                                    same client after one "does the server answer?" question (create_reachable)
    langfuse_trace_sink.py          LangfuseTraceSink: an AgentRunLogSink that turns run-log events into Langfuse
                                    observations (run -> agent, step / node -> chain, tool call -> tool,
                                    model call -> generation with tokens and cost, evaluation -> evaluator)
    langfuse_trace_sink_factory.py  LangfuseTraceSinkFactory: create(run_id, run_name, attributes) -> the sink or None
    langfuse_score_publisher.py     LangfuseScorePublisher: publish(run_id, scores) attaches evaluation scores to the
                                    trace of a run; trace_url(run_id)

The trace id of a run is always Langfuse.create_trace_id(seed=run_id), so the sink (which writes the trace) and the
publisher (which scores it, maybe from another process) agree without sharing anything but the run id.

The `langfuse` SDK is imported lazily inside langfuse_client_factory.py and langfuse_trace_sink.py, so importing this
package never needs it.
"""
