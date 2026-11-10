"""LLM-as-a-judge: a model reads evidence from a run (the log, the reports) and grades it against a written rubric.

Use a judge for questions plain code cannot answer ("is this keyword relevant to this page?", "was this a sensible
path?"). Everything code CAN check (a step finished, a title is under 60 characters) stays a deterministic evaluator:
it is exact, free and repeatable; a judge is none of those.

Files, in reading order:
    judge_verdict.py              JudgeVerdict (rating 1..5, score 0..1, reasoning, issues, suggestions) and
                                  validate_judge_answer(): the strict check of the judge's JSON answer
    judge_rubric_library.py       JudgeRubricLibrary: rubric name -> system prompt
                                  (shared/config/prompts/evals/_principles.md + <rubric>/SKILL.md)
    judge_evidence_packet.py      JudgeEvidencePacket: wraps the evidence as DATA TO GRADE and caps its size
    llm_judge.py                  LlmJudge: rubric + evidence -> model -> validated JudgeVerdict (with a repair turn)
    graded_run_activity.py        GradedRunActivity: the run WITHOUT the evaluation's own spans (a judge never grades
                                  itself)
    run_timeline_formatter.py     RunTimelineFormatter: the run log as a short text timeline a model can read
    run_facts_collector.py        RunFactsCollector: the numbers of a run (steps, calls, tokens, cost)
    improvement_plan_validation.py  validate_improvement_plan(): the strict check of the advisor's JSON answer
    agent_performance_advisor.py  AgentPerformanceAdvisor: every evaluator result + the timeline -> "how did the agent
                                  do, what should change" (the improvement plan of the evaluation report)

The evaluators that use the judge are in agent_evaluation/llm_judge_evaluators/.
"""
