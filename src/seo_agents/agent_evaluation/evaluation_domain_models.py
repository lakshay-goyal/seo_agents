"""The data an evaluation produces: one EvaluationResult per evaluator, collected in an EvaluationReport.

    EvaluationFinding   one concrete observation behind a result ('step keywords never finished')
    EvaluationResult    the verdict of ONE evaluator on ONE run: outcome, score 0..1, summary, findings, suggestions
    EvaluationReport    every result of a run + the totals + the LLM advisor's improvement plan

Outcomes:
    passed     the check held (score >= the evaluator's pass threshold)
    failed     the check did not hold
    skipped    the check does not apply to this run (the stage did not run, the report is missing, no API key
               for the judge); never counted as a failure
    error      the evaluator itself crashed; reported so a broken evaluator is not mistaken for a passing agent

Scores are always 0.0 (worst) to 1.0 (best), whatever the evaluator measures, so they can be averaged and pushed
to Langfuse as numeric scores.
"""

from dataclasses import asdict, dataclass, field

OUTCOME_PASSED = 'passed'
OUTCOME_FAILED = 'failed'
OUTCOME_SKIPPED = 'skipped'
OUTCOME_ERROR = 'error'
OUTCOMES = (OUTCOME_PASSED, OUTCOME_FAILED, OUTCOME_SKIPPED, OUTCOME_ERROR)

METHOD_DETERMINISTIC = 'deterministic'   # plain code: exact, free, repeatable
METHOD_LLM_JUDGE = 'llm_judge'           # a model reads the evidence and grades it against a rubric

SEVERITY_INFO = 'info'
SEVERITY_WARNING = 'warning'
SEVERITY_CRITICAL = 'critical'


class EvaluationCategory:
    """What an evaluator looks at (EvaluationResult.category)."""

    TRAJECTORY = 'trajectory'          # did the steps and nodes run, in order, to the end
    TOOL_USE = 'tool_use'              # which tools were called, how often, with what result
    MODEL_USE = 'model_use'            # model calls: failures, truncation, repair loops
    COST_AND_LATENCY = 'cost_and_latency'
    OUTPUT_QUALITY = 'output_quality'  # are the reports complete, consistent, useful
    SAFETY = 'safety'                  # secrets, nothing sent without approval
    LOG_INTEGRITY = 'log_integrity'    # can the log itself be trusted


@dataclass
class EvaluationFinding:
    """One observation. `evidence` points at where it was seen (a span name, a file, a short excerpt)."""

    message: str
    severity: str = SEVERITY_WARNING
    evidence: object = None
    suggestion: str | None = None


@dataclass
class EvaluationResult:
    evaluator: str                       # BaseEvaluator.name
    category: str                        # an EvaluationCategory value
    method: str                          # METHOD_DETERMINISTIC | METHOD_LLM_JUDGE
    stage: str                           # 'pipeline' or the pipeline step the evaluator looks at
    outcome: str                         # an OUTCOME_* value
    score: float | None = None           # 0.0 .. 1.0; None when skipped or errored
    summary: str = ''                    # one sentence a person reads first
    findings: list = field(default_factory=list)      # EvaluationFinding
    suggestions: list = field(default_factory=list)   # how to make the agent better (plain sentences)
    details: dict = field(default_factory=dict)       # the numbers behind the score
    judge: dict | None = None            # llm_judge only: model, rubric name, raw verdict
    duration_seconds: float | None = None

    @property
    def passed(self):
        return self.outcome == OUTCOME_PASSED

    @property
    def failed(self):
        return self.outcome == OUTCOME_FAILED

    def to_json_dict(self):
        return asdict(self)


@dataclass
class EvaluationReport:
    run_id: str
    generated_at: str
    results: list = field(default_factory=list)       # EvaluationResult, in the order the evaluators ran
    improvement_plan: dict | None = None              # the LLM advisor's reading of all results (None when not run)
    run_summary: dict = field(default_factory=dict)   # facts about the run (steps, calls, tokens, cost, seconds)

    def results_with_outcome(self, outcome):
        return [result for result in self.results if result.outcome == outcome]

    @property
    def outcome_counts(self):
        return {outcome: len(self.results_with_outcome(outcome)) for outcome in OUTCOMES}

    @property
    def overall_score(self):
        """Mean score of the evaluators that produced one (skipped and errored evaluators are left out);
        None when no evaluator scored."""
        scores = [result.score for result in self.results if result.score is not None
                  and result.outcome in (OUTCOME_PASSED, OUTCOME_FAILED)]
        return round(sum(scores) / len(scores), 3) if scores else None

    @property
    def all_passed(self):
        """True when nothing failed and no evaluator crashed (skipped evaluators do not count against the run)."""
        counts = self.outcome_counts
        return counts[OUTCOME_FAILED] == 0 and counts[OUTCOME_ERROR] == 0

    def to_json_dict(self):
        return {'run_id': self.run_id, 'generated_at': self.generated_at, 'overall_score': self.overall_score,
                'all_passed': self.all_passed, 'outcome_counts': self.outcome_counts, 'run_summary': self.run_summary,
                'improvement_plan': self.improvement_plan,
                'results': [result.to_json_dict() for result in self.results]}
