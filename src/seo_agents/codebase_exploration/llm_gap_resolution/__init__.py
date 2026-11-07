"""LLM gap resolution: the only model calls in codebase exploration, for gaps deterministic code left open.

Each gap becomes a small self-contained task packet; a cheap model answers with constrained JSON (candidate ids and
enums), code validates it and derives the edit location. Read in this order:
    llm_gap_resolver.py             LlmGapResolver: build tasks -> solve -> apply; learn route adapters (used by site_model)
    gap_task_builder.py             attribution gaps -> task packets
    gap_task_prompts.py             task -> SKILL.md prompt (shared/config/prompts/gap_workers) with limits filled in
    gap_task_solver.py              model calls: validation ladder, votes, backoff, auth fail-fast, result cache
    provider_auth_failure_latch.py  ProviderAuthFailureLatch: after an auth / credit error, skip every later model call
    gap_answer_validation.py        JSON response schemas and validators
    gap_result_applier.py           a resolved answer -> an edit on the page model (GAP_RESULT_APPLIERS_BY_TASK_KIND)
    route_adapter_learner.py        URL rules for unrecognised frameworks (the route-adapter task)
"""
