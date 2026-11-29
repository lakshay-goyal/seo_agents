"""AgentEvaluationWorkflow: evaluate one run, from its folder to a report (and scores in Langfuse).

What run(run_dir) does, in order:

    1. load      AgentRunRecordLoader: agent_run_log.jsonl (+ the reports, + the pipeline state) -> AgentRunRecord
    2. remember  write run_manifest.json so `python -m seo_agents.agent_evaluation <run_dir>` can evaluate the run
                 again later; with SEO_EVAL_KEEP_REPORTS=1 also copy the reports into <run_dir>/seo_reports
    3. evaluate  EvaluatorFactory builds the evaluators, EvaluationRunner runs them -> one EvaluationResult each
    4. advise    the LLM advisor reads all results and writes an improvement plan (skipped, with the reason kept in
                 the report as {'skipped': reason}, when the judge is off or has no API key)
    5. write     <run_dir>/evaluation/evaluation_report.json and evaluation_report.md
    6. publish   the scores to Langfuse, on the trace of the run (nothing happens when Langfuse is not configured)
    7. tell      a few terminal lines: verdict, overall score, the failed evaluators, where the report is

Scores published to Langfuse (every evaluator leaves exactly one score on the trace):

    eval.<evaluator name>            NUMERIC 0..1     an evaluator that passed or failed; comment = its summary
    eval.<evaluator name>.outcome    CATEGORICAL      an evaluator WITHOUT a score: 'skipped' or 'error'; comment =
                                                      the reason (so a missing score is never mistaken for a pass)
    eval.overall_score               NUMERIC 0..1     mean of the evaluator scores (not sent when nothing scored)
    eval.verdict                     CATEGORICAL      'passed' (nothing failed, nothing crashed) or 'failed'

Only the report is essential. The manifest, the copy of the reports, the advisor and the publisher are helpers: when
one of them fails, the failure is logged once and the report is still written.

With SEO_EVALS=0 (settings.enabled False) run() does nothing and says so. That switch is for the pipeline's
evaluation step; the command line passes enabled=True because asking for an evaluation by hand is the opposite wish.

The advisor and the publisher live in other packages (llm_judge/, external_service_clients/langfuse_tracing/). They
are imported only when no instance was passed in, and a missing module only switches that helper off.
"""

from datetime import datetime, timezone
import shutil

from seo_agents.agent_evaluation.agent_run_record.agent_run_record_loader import (KEPT_REPORTS_FOLDER_NAME,
                                                                                  AgentRunRecordLoader)
from seo_agents.agent_evaluation.evaluation_domain_models import OUTCOME_ERROR, OUTCOME_FAILED, EvaluationReport
from seo_agents.agent_evaluation.evaluation_framework.evaluation_runner import EvaluationRunner
from seo_agents.agent_evaluation.evaluation_framework.evaluator_factory import EvaluatorFactory
from seo_agents.agent_evaluation.evaluation_report_output.evaluation_report_writer import EvaluationReportWriter
from seo_agents.agent_evaluation.evaluation_report_output.run_summary_builder import RunSummaryBuilder
from seo_agents.agent_evaluation.evaluation_settings import EvaluationSettings
from seo_agents.shared.errors.error_reporting import describe_error, log_failure
from seo_agents.shared.workflow_support.step_logger import log

EVALUATION_FOLDER_NAME = 'evaluation'
SCORE_NAME_PREFIX = 'eval.'
OVERALL_SCORE_NAME = SCORE_NAME_PREFIX + 'overall_score'
VERDICT_SCORE_NAME = SCORE_NAME_PREFIX + 'verdict'
SCORE_COMMENT_CHARS = 500
SKIPPED_BECAUSE_SWITCHED_OFF = 'SEO_EVALS=0'
ERROR_TEXT_LIMIT = 300


class AgentEvaluationWorkflow:
    """Evaluates one run folder. Every collaborator can be replaced through the constructor (tests pass fakes)."""

    def __init__(self, *, settings=None, record_loader=None, evaluator_factory=None, runner=None, advisor=None,
                 report_writer=None, score_publisher=None, run_summary_builder=None):
        self.settings = settings or EvaluationSettings.from_environment()
        self.record_loader = record_loader or AgentRunRecordLoader()
        self.evaluator_factory = evaluator_factory or EvaluatorFactory(settings=self.settings)
        self.runner = runner or EvaluationRunner()
        self.advisor = advisor                    # None = build the real one when it is first needed
        self.report_writer = report_writer or EvaluationReportWriter()
        self.score_publisher = score_publisher    # None = build the real one when it is first needed
        self.run_summary_builder = run_summary_builder or RunSummaryBuilder()

    # ------------------------------------------------------------------ the workflow
    def run(self, run_dir, *, reports_dir=None, pipeline_state=None):
        """Evaluate the run in `run_dir`; returns where the report is and the verdict:
        {'out_dir', 'report_path', 'markdown_path', 'overall_score', 'all_passed', 'outcome_counts', 'trace_url'}
        (all None, plus 'skipped': 'SEO_EVALS=0', when the evaluations are switched off)."""
        if not self.settings.enabled:
            log('evaluation skipped: ' + SKIPPED_BECAUSE_SWITCHED_OFF)
            return {'out_dir': None, 'report_path': None, 'markdown_path': None, 'overall_score': None,
                    'all_passed': None, 'outcome_counts': None, 'trace_url': None,
                    'skipped': SKIPPED_BECAUSE_SWITCHED_OFF}
        run_record = self.record_loader.load(run_dir, reports_dir=reports_dir, pipeline_state=pipeline_state)
        self.remember_run_for_later_evaluation(run_record)
        results = self.runner.run(self.create_evaluators(), run_record)
        report = EvaluationReport(run_id=run_record.run_id,
                                  generated_at=datetime.now(timezone.utc).isoformat(timespec='seconds'),
                                  results=results, run_summary=self.run_summary_builder.build(run_record))
        report.improvement_plan = self.improvement_plan(run_record, results)
        out_dir = run_record.run_dir / EVALUATION_FOLDER_NAME
        written = self.report_writer.write(report, out_dir)
        trace_url = self.publish_scores(report)
        self.log_verdict(report, written, trace_url)
        return {'out_dir': str(out_dir), 'report_path': written['report_path'],
                'markdown_path': written['markdown_path'], 'overall_score': report.overall_score,
                'all_passed': report.all_passed, 'outcome_counts': report.outcome_counts, 'trace_url': trace_url}

    # ------------------------------------------------------------------ 2. remember
    def remember_run_for_later_evaluation(self, run_record):
        """Both steps are a convenience for a later re-evaluation; when one fails the evaluation itself goes on."""
        try:
            self.record_loader.write_manifest(run_record.run_dir, run_record.run_id, run_record.reports_dir,
                                              run_record.pipeline_state)
        except Exception as error:  # noqa: BLE001 - see the docstring
            log_failure('evaluation: could not write the run manifest', error, ERROR_TEXT_LIMIT)
        if not self.settings.keep_reports:
            return
        try:
            self.copy_reports_into_run_folder(run_record)
        except Exception as error:  # noqa: BLE001 - see the docstring
            log_failure('evaluation: could not copy the reports into the run folder', error, ERROR_TEXT_LIMIT)

    @staticmethod
    def copy_reports_into_run_folder(run_record):
        source = run_record.reports_dir
        target = run_record.run_dir / KEPT_REPORTS_FOLDER_NAME
        if source is None or source.resolve() == target.resolve():
            return   # no reports, or the run is already being evaluated from its kept copy
        if target.resolve().is_relative_to(source.resolve()):
            raise ValueError('the run folder is inside the reports folder ' + str(source)
                             + ': a folder cannot be copied into itself')
        shutil.copytree(source, target, dirs_exist_ok=True)

    # ------------------------------------------------------------------ 3. evaluate
    def create_evaluators(self):
        unknown = self.evaluator_factory.unknown_requested_names()
        if unknown:
            log('evaluation: WARNING: SEO_EVAL_ONLY names no evaluator called ' + ', '.join(unknown)
                + ' (python -m seo_agents.agent_evaluation --list shows the names)')
        return self.evaluator_factory.create_all_in_run_order()

    # ------------------------------------------------------------------ 4. advise
    def improvement_plan(self, run_record, results):
        """The advisor's plan (a dict), or {'skipped': reason} when it could not be written."""
        try:
            advisor = self.advisor or self.default_advisor()
            reason = advisor.unavailable_reason()
            if reason:
                return {'skipped': str(reason)}
            plan = advisor.advise(run_record, results)
            if plan is None:   # the advisor tried and gave up (unusable answers, provider down); it kept the reason
                return {'skipped': str(getattr(advisor, 'last_failure_reason', None) or 'the advisor wrote no plan')}
            return plan
        except ImportError as error:
            return {'skipped': 'the improvement advisor is not installed: ' + describe_error(error, ERROR_TEXT_LIMIT)}
        except Exception as error:  # noqa: BLE001 - the plan is an extra; the report is written without it
            return {'skipped': log_failure('evaluation: the improvement advisor failed', error, ERROR_TEXT_LIMIT)}

    def default_advisor(self):
        from seo_agents.agent_evaluation.llm_judge.agent_performance_advisor import AgentPerformanceAdvisor
        return AgentPerformanceAdvisor(settings=self.settings)

    # ------------------------------------------------------------------ 6. publish
    def publish_scores(self, report):
        """Send the scores to Langfuse; returns the URL of the run's trace (None when there is none)."""
        try:
            publisher = self.score_publisher or self.default_score_publisher()
            published = publisher.publish(report.run_id, self.langfuse_scores(report))
            if published:
                log('evaluation: ' + str(published) + ' scores published to Langfuse')
            return publisher.trace_url(report.run_id)
        except ImportError:
            return None   # the Langfuse client package is not part of this installation: nothing to publish to
        except Exception as error:  # noqa: BLE001 - the report is already on disk; Langfuse is an extra copy
            log_failure('evaluation: publishing the scores to Langfuse failed', error, ERROR_TEXT_LIMIT)
            return None

    def default_score_publisher(self):
        from seo_agents.external_service_clients.langfuse_tracing.langfuse_score_publisher import LangfuseScorePublisher
        return LangfuseScorePublisher()

    @staticmethod
    def langfuse_scores(report):
        """The score dicts of the scheme in the module docstring."""
        scores = []
        for result in report.results:
            metadata = {'outcome': result.outcome, 'category': result.category, 'method': result.method,
                        'stage': result.stage}
            comment = str(result.summary)[:SCORE_COMMENT_CHARS]
            if result.score is None:
                scores.append({'name': SCORE_NAME_PREFIX + result.evaluator + '.outcome', 'value': result.outcome,
                               'data_type': 'CATEGORICAL', 'comment': comment, 'metadata': metadata})
            else:
                scores.append({'name': SCORE_NAME_PREFIX + result.evaluator, 'value': result.score,
                               'data_type': 'NUMERIC', 'comment': comment, 'metadata': metadata})
        counts_text = ', '.join(str(count) + ' ' + outcome for outcome, count in report.outcome_counts.items())
        if report.overall_score is not None:
            scores.append({'name': OVERALL_SCORE_NAME, 'value': report.overall_score, 'data_type': 'NUMERIC',
                           'comment': counts_text, 'metadata': report.outcome_counts})
        scores.append({'name': VERDICT_SCORE_NAME, 'value': 'passed' if report.all_passed else 'failed',
                       'data_type': 'CATEGORICAL', 'comment': counts_text, 'metadata': report.outcome_counts})
        return scores

    # ------------------------------------------------------------------ 7. tell
    @staticmethod
    def log_verdict(report, written, trace_url):
        counts = report.outcome_counts
        log('evaluation: ' + ('PASSED' if report.all_passed else 'FAILED') + ', overall score '
            + ('n/a' if report.overall_score is None else str(report.overall_score)) + ' ('
            + ', '.join(str(count) + ' ' + outcome for outcome, count in counts.items()) + ')')
        for outcome, label in ((OUTCOME_FAILED, 'failed evaluators'), (OUTCOME_ERROR, 'crashed evaluators')):
            names = [result.evaluator for result in report.results_with_outcome(outcome)]
            if names:
                log('evaluation: ' + label + ': ' + ', '.join(names))
        log('evaluation report: ' + written['markdown_path'])
        if trace_url:
            log('evaluation: Langfuse trace: ' + trace_url)
