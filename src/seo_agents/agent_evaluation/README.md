# agent_evaluation: how well did a run go?

Pipeline step 8, and a command you can run on any finished run. It reads the run log
(`agent_run_log.jsonl`, written by `shared/observability/`) and the reports the run produced, asks many small
questions about them, and writes one report with a verdict, the findings and an improvement plan.

Full guide (run log, Langfuse, judge design, edge cases): [`docs/observability-and-evals.md`](../../../docs/observability-and-evals.md).

## Run it

```sh
python -m seo_agents.agent_evaluation --list                                  # every evaluator and what it checks
python -m seo_agents.agent_evaluation seo_agent_runs/<run id>                 # evaluate a run
python -m seo_agents.agent_evaluation seo_agent_runs/<run id> --no-llm-judge  # deterministic only: no model call
python -m seo_agents.agent_evaluation seo_agent_runs/<run id> --only model_cost_budget,keyword_relevance_judge
```

Output: `<run folder>/evaluation/evaluation_report.md` (read this) and `evaluation_report.json` (for programs), plus
scores on the run's trace in Langfuse when Langfuse is configured.

## The five ideas

1. **An evaluator is one question.** `BaseEvaluator.evaluate(run) -> EvaluationResult`. Nothing else is required.
2. **Every evaluator returns the same shape**: outcome (`passed` / `failed` / `skipped` / `error`), score 0..1, one
   sentence, findings with evidence, suggestions. That is why one report, one table and one Langfuse score scheme
   work for all of them.
3. **Evaluators see an `AgentRunRecord`, never the agent.** The record is built from files, so an evaluator can be
   tried on a run from last week, or on a run written by hand in a test (`SyntheticRunBuilder`,
   `SyntheticReportsBuilder`).
4. **Code where code can decide, a model where it cannot.** "Did every step finish?" is code: exact and free. "Are
   these keywords relevant to this page?" is an LLM judge with a written rubric.
5. **`skipped` and `error` are not `failed`.** A stage that did not run, a missing key or a crashed evaluator says
   nothing about the agent, and the report keeps them apart.

## Reading order

| File / folder | What is in it |
| --- | --- |
| `evaluation_domain_models.py` | `EvaluationResult`, `EvaluationFinding`, `EvaluationReport`, the outcome / category constants |
| `evaluation_framework/base_evaluator.py` | `BaseEvaluator`: the template (`not_applicable_reason`, `evaluate`, `evaluate_safely`) and the result builders `passed()` / `failed()` / `skipped()` |
| `agent_run_record/agent_run_record.py` | `AgentRunRecord`: `pipeline_steps()`, `workflow_nodes()`, `tool_calls()`, `model_calls()`, `point_events()`, `children_of()`, `model_usage()`, `read_report_json()` |
| `agent_run_record/agent_run_record_loader.py` | run folder -> `AgentRunRecord` |
| `agent_run_record/synthetic_run_builder.py` | write a run by hand for a test |
| `trajectory_evaluators/` | one module per deterministic evaluator over the LOG; start with `pipeline_step_completion_evaluator.py` |
| `report_output_evaluators/` | one module per deterministic evaluator over the REPORTS |
| `llm_judge/` | `LlmJudge` (rubric + evidence -> `JudgeVerdict`), the rubric library, the evidence packet, `AgentPerformanceAdvisor` |
| `llm_judge_evaluators/` | `BaseLlmJudgeEvaluator` and one module per judged question; start with `keyword_relevance_judge.py` |
| `evaluation_framework/evaluator_factory.py`, `evaluation_runner.py` | build all evaluators in run order; run them, one failure never stops the rest |
| `evaluation_report_output/` | the run summary, the JSON and Markdown report |
| `agent_evaluation_workflow.py` | `AgentEvaluationWorkflow`: load -> evaluate -> advise -> write -> publish scores |
| `evaluation_command_line.py` | the command line |
| `evaluation_settings.py` | every `SEO_EVAL_*` switch and budget |

Rubrics of the judge: `shared/config/prompts/evals/<rubric>/SKILL.md` (shared rules in `_principles.md`).

## Add an evaluator

1. One module with one `BaseEvaluator` subclass (`name`, `category`, `description`, `evaluate`).
2. One line in the tuple of its package (`TRAJECTORY_EVALUATOR_CLASSES`, `REPORT_OUTPUT_EVALUATOR_CLASSES` or
   `LLM_JUDGE_EVALUATOR_CLASSES`).
3. Tests built with `SyntheticRunBuilder`: a healthy run passes, each failure it should catch fails, a run where the
   question does not apply is skipped.

A worked example is in the [guide](../../../docs/observability-and-evals.md#add-an-evaluator).

## Reuse for another agent

`evaluation_framework/`, `evaluation_report_output/`, `evaluation_domain_models.py` and the judge core
(`llm_judge/llm_judge.py`, `judge_verdict.py`, `judge_evidence_packet.py`) depend only on the event format and on
`EvaluationResult`. What is specific to this agent: the pipeline step names in
`shared/observability/agent_run_event.py`, the ready-made healthy run in `SyntheticRunBuilder`, the report paths the
report evaluators and judge samplers read, and the rubric texts. For another agent: emit `AgentRunEvent`s from its
steps, tools and model calls (`AgentRunLogger`), keep the framework, and write evaluators and rubrics for its own
outputs.

## Rules of the layer

`agent_evaluation` imports `shared/`, `external_service_clients/` and `exploration_report_reader/` only. It never
imports a stage, and no stage imports it (`tests/test_import_boundaries.py`): the agent must not depend on, or be
able to see, the code that grades it.
