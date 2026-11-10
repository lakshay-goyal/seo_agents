# ADR 0007: One structured run log, local Langfuse, and evaluations as pipeline step 8

Status: accepted (2026-11-10).

## Context

A run printed timestamped lines (`step_logger`) and a JSONL of model-call token counts (`SEO_TRACE`). That answered
"did it finish and what did it cost" but not "which node ran, which tool did it call with what, what did the model
see and answer, where did it retry". Nothing checked the quality of a run afterwards: a step could "succeed" and
write an empty or wrong report, and nobody would know until reading the PR.

The owner wants three things, all on the local machine: every step and tool call logged through one logging class,
traces in a self-hosted Langfuse, and several evaluations of each run, including an LLM judge that reads the log and
says how to improve the agent.

## Decisions

1. **One event log is the source of truth.** `AgentRunLogger` (`shared/observability/`) records `AgentRunEvent`s:
   spans (`started` + `finished`) of kind run / pipeline_step / workflow_node / tool_call / model_call / operation /
   evaluation, and point events (messages, rejected answers, provider errors). The terminal, the JSONL file
   (`agent_run_log.jsonl`) and Langfuse are *sinks* of that one stream, so they can never disagree, and the
   evaluators read exactly what a person sees in Langfuse.
2. **Instrument at the seams, not at every call site.** Four seams cover the whole agent:
   the orchestrator wraps each pipeline step; each workflow wraps its nodes at `add_node`
   (`logged_workflow_node`); `ToolCallInstrumentor` wraps the public methods of every class in the existing
   `TOOL_CLASSES` registry; a LangChain callback on every chat model built by `ChatModelFactory` records model calls.
   The 300 existing `log()` / `start()` / `done()` lines reach the log through a listener on `step_logger`.
   No stage code had to learn a new logging habit.
3. **Disabled by default in-process.** Until an entry point configures a run (`AgentRunObservability`), the
   process-wide logger is a no-op. Unit tests and library use behave exactly as before.
4. **Langfuse is an adapter, not a dependency of the agent.** `external_service_clients/langfuse_tracing/` mirrors
   the event stream as one trace per run (trace id derived from the run id, so the container's `analyze` and
   `publish` phases and the evaluation scores all land on the same trace). No keys, or Langfuse unreachable: the run
   continues with the JSONL log only. We did not use Langfuse's LangChain callback: it follows the OpenTelemetry
   context, which thread pools in the stages do not carry, so traces would fragment; explicit parent ids do not.
5. **Secrets never enter the log.** `SecretRedactor` replaces the values of secret-looking environment variables and
   known token shapes in every event before any sink sees it; payloads are summarised and size-capped.
6. **Evaluations are step 8 of the pipeline, after the bundle.** They judge the agent, not the client's site, so the
   evaluation report stays out of the pull request. The step is optional like steps 4-6: a broken evaluation is
   recorded and never fails the run.
7. **Two kinds of evaluator, one interface.** `BaseEvaluator.evaluate(run) -> EvaluationResult` (outcome passed /
   failed / skipped / error, score 0..1, findings, suggestions). *Deterministic* evaluators are plain code over the
   log (trajectory, tools, model calls, cost, safety) and over the reports (integrity, constraints, cross-stage
   consistency): exact, free, repeatable. *LLM-judge* evaluators grade what code cannot (relevance, usefulness,
   faithfulness, quality of the path taken) against a written 1-5 rubric. An improvement advisor reads all results
   and writes the "what to change" plan.
8. **`skipped` and `error` are not `failed`.** A stage that did not run, a missing API key or a judge outage is
   `skipped` with the reason; a crashing evaluator is `error`. Neither is counted as the agent failing.
9. **The judge reuses the agent's model layer** (`ChatModelFactory`, the validate-and-repair loop, SKILL.md prompts
   under `shared/config/prompts/evals/`), reasons before it rates, runs at temperature 0, and receives the evidence
   as data with an explicit rule to ignore instructions inside it (report text comes from websites and models).
10. **Evaluators are tested with hand-written runs.** `SyntheticRunBuilder` (logs) and `SyntheticReportsBuilder`
    (report trees) describe a situation in a few lines, so every evaluator has a "healthy run passes" test and a test
    for each failure it is meant to catch. The agent is never run to test an evaluator.

## Consequences

- The pipeline has 8 steps; `SeoPipelineState.evaluation_dir` points at `<run folder>/evaluation/`.
- New layers: `shared/observability` (imports `workflow_support` + `errors` only), `agent_observability`
  (shared + clients), `agent_evaluation` (shared + clients + report reader; never a stage, and no stage imports it).
  `tests/test_import_boundaries.py` enforces them.
- A run writes `<SEO_RUN_LOG_DIR>/<run id>/agent_run_log.jsonl` inside the container; the host copies the run folder
  to `./seo_agent_runs/<run id>/` because the container is removed after the run.
- The LLM judge costs model calls on every run (`SEO_EVAL_LLM_JUDGE=0` turns it off; the deterministic evaluators
  cost nothing). Judge calls are labelled `evals:<rubric>` and excluded from what the judge grades.
- `langfuse` becomes a project dependency (installed in the sandbox with the others).
- A judge score is an opinion of a model: use it to find runs worth reading, and trust the deterministic evaluators
  for pass / fail gates.
