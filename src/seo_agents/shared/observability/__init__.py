"""The structured agent run log: what every step, workflow node, tool call and model call did, as events.

This package only knows how to describe and record events. It imports nothing but shared/workflow_support and
shared/errors, so every stage and every client can use it.

Files, in reading order:
    agent_run_event.py         AgentRunEvent + the kinds, statuses and attribute names (THE contract: writers and
                               evaluators both follow its module docstring)
    agent_run_logger.py        AgentRunLogger: span() / start_span() / finish_span() / point(); the process-wide
                               logger (get_agent_run_logger()), disabled until a run is configured
    agent_run_log_sinks.py     where events go: JsonlFileLogSink (agent_run_log.jsonl), ConsoleLogSink, InMemoryLogSink
    secret_redactor.py         SecretRedactor: credentials never reach the log
    payload_summarizer.py      PayloadSummarizer: any value -> a small JSON-safe summary
    observability_settings.py  ObservabilitySettings.from_environment(): the SEO_OBSERVABILITY / SEO_RUN_* variables
    workflow_node_logging.py   logged_workflow_node(): a LangGraph node as a 'workflow_node' span; current_agent_key()

Who builds on it:
    agent_observability/                         starts and ends the logging of one run (sinks, tool-call instrumentation)
    external_service_clients/langfuse_tracing/   the Langfuse sink and score publisher
    agent_evaluation/                            reads the log back and evaluates the run
"""
