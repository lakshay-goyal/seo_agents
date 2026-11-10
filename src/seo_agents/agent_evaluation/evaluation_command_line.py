"""Command line of the evaluations:

    python -m seo_agents.agent_evaluation <run_dir> [--reports-dir DIR] [--no-llm-judge] [--only NAME[,NAME]]
                                                    [--fail-on-failed]
    python -m seo_agents.agent_evaluation --list

<run_dir> is the folder of one run (it holds agent_run_log.jsonl; the agent prints it at the end of a run), or the
log file itself. The report is written to <run_dir>/evaluation/evaluation_report.{json,md}.

    --reports-dir DIR    the seo_reports/ folder of that run (default: <run_dir>/seo_reports, else the folder
                         recorded in run_manifest.json when it still exists)
    --no-llm-judge       deterministic evaluators only: no model call, no cost (same as SEO_EVAL_LLM_JUDGE=0)
    --only NAME[,NAME]   run only these evaluators (same as SEO_EVAL_ONLY)
    --list               print every evaluator (name, method, stage, category, description) and exit; needs no run
    --fail-on-failed     exit with code 1 when an evaluator failed or crashed, so the command can gate CI

Exit codes: 0 the evaluation ran (whatever the verdict, unless --fail-on-failed); 1 with --fail-on-failed and a
failed or crashed evaluator; 2 invalid input (no such run folder, an empty run log, an unknown evaluator name).

Asking for an evaluation here always evaluates: SEO_EVALS=0 only switches off the evaluation step of the pipeline.

    parse_args(argv)                        the arguments
    settings_from(args)                     EvaluationSettings from the environment, adjusted by the arguments
    main(argv=None, workflow_factory=...)   the command; returns the exit code
"""

import argparse
from dataclasses import replace
from pathlib import Path

from seo_agents.agent_evaluation.agent_evaluation_workflow import AgentEvaluationWorkflow
from seo_agents.agent_evaluation.evaluation_framework.evaluator_factory import (DuplicateEvaluatorNameError,
                                                                                EvaluatorFactory)
from seo_agents.agent_evaluation.evaluation_settings import EvaluationSettings
from seo_agents.shared.config.environment_settings import drop_blank_env, load_env_files
from seo_agents.shared.errors.error_reporting import exit_on_error, reject_input
from seo_agents.shared.errors.exit_codes import EXIT_FAILURE, EXIT_OK
from seo_agents.shared.observability.agent_run_log_sinks import RUN_LOG_FILE_NAME


def parse_args(argv=None):
    parser = argparse.ArgumentParser(prog='python -m seo_agents.agent_evaluation')
    parser.add_argument('run_dir', nargs='?', help='run folder (holds ' + RUN_LOG_FILE_NAME + '), or the log file itself')
    parser.add_argument('--reports-dir', help='seo_reports/ folder of the run (default: taken from the run folder)')
    parser.add_argument('--no-llm-judge', action='store_true', help='deterministic evaluators only (no model calls)')
    parser.add_argument('--only', help='comma-separated evaluator names: run only these')
    parser.add_argument('--list', action='store_true', help='print every evaluator and exit')
    parser.add_argument('--fail-on-failed', action='store_true', help='exit 1 when an evaluator failed or crashed')
    return parser.parse_args(argv)


def settings_from(args):
    """The environment's settings; --no-llm-judge and --only win over SEO_EVAL_LLM_JUDGE and SEO_EVAL_ONLY, and
    `enabled` is always True (SEO_EVALS=0 is about the pipeline step, not about this explicit command)."""
    settings = replace(EvaluationSettings.from_environment(), enabled=True)
    if args.no_llm_judge:
        settings = replace(settings, llm_judge_enabled=False)
    if args.only:
        settings = replace(settings, only_evaluators=tuple(name.strip() for name in args.only.split(',') if name.strip()))
    return settings


def print_evaluator_list(evaluator_factory):
    for row in evaluator_factory.describe_all():
        print(row['name'] + '  [' + row['method'] + ', stage ' + row['stage'] + ', ' + row['category'] + ']')
        print('    ' + row['description'])


def run_log_problem(run_dir):
    """Why `run_dir` cannot be evaluated (a sentence), or None when it holds a non-empty run log."""
    if not run_dir:
        return 'give the run folder to evaluate (or --list to see the evaluators)'
    path = Path(run_dir)
    if not path.exists():
        return 'run folder not found: ' + str(path)
    log_path = path if path.is_file() else path / RUN_LOG_FILE_NAME
    if not log_path.is_file() or log_path.stat().st_size == 0:
        return ('no run log to evaluate: ' + str(log_path) + ' is missing or empty (the agent writes it when '
                'SEO_OBSERVABILITY is on)')
    return None


def main(argv=None, workflow_factory=AgentEvaluationWorkflow):
    """workflow_factory(settings=...) builds the workflow (tests pass one that returns a workflow with fakes)."""
    args = parse_args(argv)
    load_env_files()
    drop_blank_env(prefixes=('SEO_EVAL_',))
    settings = settings_from(args)
    with exit_on_error(DuplicateEvaluatorNameError):
        evaluator_factory = EvaluatorFactory(settings=settings)
        if args.list:
            print_evaluator_list(evaluator_factory)
            return EXIT_OK
        unknown = evaluator_factory.unknown_requested_names()
    if unknown:
        return reject_input('no evaluator is called ' + ', '.join(unknown) + ' (--list shows the names)')
    problem = run_log_problem(args.run_dir)
    if problem:
        return reject_input(problem)
    with exit_on_error(DuplicateEvaluatorNameError, OSError):
        result = workflow_factory(settings=settings).run(args.run_dir, reports_dir=args.reports_dir)
    return EXIT_FAILURE if args.fail_on_failed and not result['all_passed'] else EXIT_OK
