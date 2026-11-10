"""The small framework every evaluator plugs into. Nothing here knows anything about SEO: it would evaluate any agent
that writes an agent run log.

Files, in reading order:
    base_evaluator.py       BaseEvaluator: the shape of one evaluator (name, category, description, evaluate(run))
                            and the result builders passed() / failed() / scored() / skipped()
    evaluator_factory.py    EvaluatorFactory: builds every evaluator in run order (trajectory, report output, LLM
                            judge), applies SEO_EVAL_ONLY, refuses duplicate names
    evaluation_runner.py    EvaluationRunner: runs them one by one, logs each as an `evaluation` span, and keeps one
                            broken evaluator from stopping the others

Adding an evaluator = one BaseEvaluator subclass in its own module + one line in the tuple of its package
(trajectory_evaluators/, report_output_evaluators/ or llm_judge_evaluators/). Nothing in this folder changes.
"""
