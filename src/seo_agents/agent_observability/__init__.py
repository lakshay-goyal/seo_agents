"""Switches the structured agent run log on for one run and feeds it with tool calls.

shared/observability/ knows how to describe and record events; this package starts and ends the logging of one run
and makes the tools emit their events. It imports shared/ and external_service_clients/ only: never a stage package
(the tool classes are loaded by name through shared/config/agent_tool_registry.py) and never agent_evaluation/.

Files, in reading order:
    agent_run_observability.py   AgentRunObservability: start() / finish() / observed_run() of one run: run folder,
                                 logger + sinks (JSONL, terminal, Langfuse), step-logger lines, tool-call logging,
                                 the 'run' span
    tool_call_instrumentor.py    ToolCallInstrumentor: wraps the public methods of every class in TOOL_CLASSES in a
                                 'tool_call' span for the length of a run (with a per-method limit on full events)

The other event sources live next to the code they observe:
    shared/observability/workflow_node_logging.py                             'workflow_node' spans (LangGraph nodes)
    external_service_clients/openrouter_llm/model_call_event_recorder.py      'model_call' spans (LangChain callback)
    external_service_clients/openrouter_llm/validated_skill_writer.py         'validation_rejected' points
    external_service_clients/openrouter_llm/model_call_retry.py               'provider_error' points
"""
