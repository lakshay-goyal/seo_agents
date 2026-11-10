"""EvaluationSettings: every environment variable that controls the evaluations, read in one place.

Switches
    SEO_EVALS                     '0' skips the evaluation step of the pipeline (default on)
    SEO_EVAL_LLM_JUDGE            '0' skips the LLM-judge evaluators and the improvement advisor (default on; they are
                                  also skipped, with the reason in the report, when OPENROUTER_API_KEY is not set)
    SEO_EVAL_ONLY                 comma-separated evaluator names: run only these (default: all)
    SEO_EVAL_KEEP_REPORTS         '1' copies seo_reports/ into the run folder so the run can be re-evaluated after the
                                  sandbox container is gone (default off: the reports can be large)

LLM judge
    SEO_EVAL_JUDGE_TIER           model tier of the judge: small | haiku | mid (default mid; use a model at least as
                                  strong as the one being judged)
    SEO_EVAL_JUDGE_SAMPLE_SIZE    items (keywords, proposals, drafts, model calls) each judge evaluator samples (default 5)
    SEO_EVAL_JUDGE_PASS_SCORE     lowest 1-5 judge score that counts as passed (default 4)
    SEO_EVAL_JUDGE_EVIDENCE_CHARS longest evidence text sent to the judge per evaluation (default 24000)

Budgets (a deterministic evaluator fails when the run goes over)
    SEO_EVAL_MAX_RUN_SECONDS         whole run (default 3600)
    SEO_EVAL_MAX_STEP_SECONDS        one pipeline step (default 1800)
    SEO_EVAL_MAX_COST_USD            model cost of the run (default 2.0)
    SEO_EVAL_MAX_MODEL_CALLS         model calls of the run (default 400)
    SEO_EVAL_MAX_TOOL_ERROR_RATE     failed tool calls / tool calls (default 0.10)
    SEO_EVAL_MAX_MODEL_ERROR_RATE    failed model calls / model calls (default 0.10)
    SEO_EVAL_MAX_REJECTION_RATE      rejected model answers / model calls (default 0.30)
    SEO_EVAL_MAX_REPEATED_TOOL_CALLS identical tool calls (same tool, method and input) inside one workflow node
                                     before it counts as a loop (default 5)

A value that cannot be parsed falls back to its default: a typo in a budget must not stop the evaluation.
"""

from dataclasses import dataclass
import os

OFF_VALUES = {'0', 'false', 'no', 'off'}
JUDGE_TIERS = ('small', 'haiku', 'mid')


def flag(env, name, default):
    """True / False for an on-off variable; `default` when it is unset or empty (`.env.example` lists every name
    with an empty value, and a copied line must not switch anything off)."""
    value = env.get(name)
    if value is None or value.strip() == '':
        return default
    return value.strip().lower() not in OFF_VALUES


def number(env, name, default, *, minimum=0.0, cast=float):
    """cast(env[name]) when it parses and is >= minimum, else `default`."""
    try:
        value = cast(env.get(name, ''))
    except (TypeError, ValueError):
        return default
    return value if value >= minimum else default


@dataclass(frozen=True)
class EvaluationSettings:
    enabled: bool = True
    llm_judge_enabled: bool = True
    only_evaluators: tuple = ()
    keep_reports: bool = False
    judge_tier: str = 'mid'
    judge_sample_size: int = 5
    judge_pass_score: int = 4
    judge_evidence_chars: int = 24000
    max_run_seconds: float = 3600.0
    max_step_seconds: float = 1800.0
    max_cost_usd: float = 2.0
    max_model_calls: int = 400
    max_tool_error_rate: float = 0.10
    max_model_error_rate: float = 0.10
    max_rejection_rate: float = 0.30
    max_repeated_tool_calls: int = 5

    @classmethod
    def from_environment(cls, environment=None):
        env = os.environ if environment is None else environment
        tier = (env.get('SEO_EVAL_JUDGE_TIER') or 'mid').strip().lower()
        only = tuple(name.strip() for name in (env.get('SEO_EVAL_ONLY') or '').split(',') if name.strip())
        return cls(
            enabled=flag(env, 'SEO_EVALS', True),
            llm_judge_enabled=flag(env, 'SEO_EVAL_LLM_JUDGE', True),
            only_evaluators=only,
            keep_reports=flag(env, 'SEO_EVAL_KEEP_REPORTS', False),
            judge_tier=tier if tier in JUDGE_TIERS else 'mid',
            judge_sample_size=number(env, 'SEO_EVAL_JUDGE_SAMPLE_SIZE', 5, minimum=1, cast=int),
            judge_pass_score=min(5, number(env, 'SEO_EVAL_JUDGE_PASS_SCORE', 4, minimum=1, cast=int)),
            judge_evidence_chars=number(env, 'SEO_EVAL_JUDGE_EVIDENCE_CHARS', 24000, minimum=1000, cast=int),
            max_run_seconds=number(env, 'SEO_EVAL_MAX_RUN_SECONDS', 3600.0, minimum=1),
            max_step_seconds=number(env, 'SEO_EVAL_MAX_STEP_SECONDS', 1800.0, minimum=1),
            max_cost_usd=number(env, 'SEO_EVAL_MAX_COST_USD', 2.0),
            max_model_calls=number(env, 'SEO_EVAL_MAX_MODEL_CALLS', 400, minimum=1, cast=int),
            max_tool_error_rate=number(env, 'SEO_EVAL_MAX_TOOL_ERROR_RATE', 0.10),
            max_model_error_rate=number(env, 'SEO_EVAL_MAX_MODEL_ERROR_RATE', 0.10),
            max_rejection_rate=number(env, 'SEO_EVAL_MAX_REJECTION_RATE', 0.30),
            max_repeated_tool_calls=number(env, 'SEO_EVAL_MAX_REPEATED_TOOL_CALLS', 5, minimum=1, cast=int))
