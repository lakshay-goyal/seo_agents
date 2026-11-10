"""Evaluating the agent: how well did a run go, and what should be improved?

The idea in plain words. While the agent runs, everything it does is written to a run log (shared/observability/):
every pipeline step, workflow node, tool call and model call. When the run is over this package reads that log and
the reports the run produced, and asks many small questions about them. Each question is one EVALUATOR, and each
evaluator returns the same thing: an outcome (passed / failed / skipped / error), a score from 0 to 1, a sentence,
the findings behind it and suggestions. There are two kinds:

    deterministic    plain code: "did every step finish?", "is the report valid?". Exact, free, repeatable.
    LLM judge        a model reads evidence from the run and grades it against a written rubric: "are these
                     keywords relevant to their page?". For questions code cannot answer.

All results go into one report (JSON for programs, Markdown for people) and, as scores, onto the run's trace in
Langfuse. An LLM advisor finally reads every result and writes an improvement plan.

Folders and files, in reading order:

    evaluation_domain_models.py      EvaluationResult, EvaluationFinding, EvaluationReport: what an evaluation produces
    evaluation_settings.py           EvaluationSettings: every SEO_EVAL_* switch and budget
    agent_run_record/                AgentRunRecord: the run as evaluators see it (spans, events, reports);
                                     the loader that builds it from a run folder; SyntheticRunBuilder for tests
    evaluation_framework/            BaseEvaluator (the shape of an evaluator), EvaluatorFactory (builds them all),
                                     EvaluationRunner (runs them, one failure never stops the rest)
    trajectory_evaluators/           deterministic evaluators that read the run LOG
    report_output_evaluators/        deterministic evaluators that read the REPORTS
    llm_judge/                       the judge model, its rubrics, and the improvement advisor
    llm_judge_evaluators/            evaluators that ask the judge
    evaluation_report_output/        the run summary and the report files
    agent_evaluation_workflow.py     AgentEvaluationWorkflow: load -> evaluate -> advise -> write -> publish
    evaluation_command_line.py       the command line

It runs in two ways, both through AgentEvaluationWorkflow:

    pipeline step 8 ('evaluate')                         right after the run, inside the pipeline (SEO_EVALS=0 skips it)
    python -m seo_agents.agent_evaluation <run_dir>      any time later, on a run folder (add --list to see the evaluators)

To add an evaluator: one BaseEvaluator subclass in its own module, and one line in the tuple of its package.
"""
