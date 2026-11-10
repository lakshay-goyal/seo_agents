"""CLI for step 5 (on-page + technical SEO proposals): python -m seo_agents.seo_optimization <seo_reports dir> [--site-url URL] [--pages ID|URL ...] [--publish]

--publish commits seo_reports/onpage/ in the git checkout that contains the reports dir and pushes the current
branch (use a checkout of the exploration PR branch so the proposals land on the same PR).

The workflow runs inside one observed run (agent_observability), so this single-stage run also writes an agent run
folder (and a Langfuse trace when Langfuse is configured).
"""

import argparse

from seo_agents.shared.config.environment_settings import drop_blank_env, load_env_files
from seo_agents.shared.errors.error_reporting import exit_on_error
from seo_agents.shared.errors.exceptions import ConfigurationError
from seo_agents.shared.workflow_support.step_logger import log
from seo_agents.shared.precondition_verifiers.environment_verifier import EnvironmentVerifier

MODEL_SETTINGS = ('OPENROUTER_SMALL_MODEL', 'OPENROUTER_MID_MODEL', 'OPENROUTER_MODEL', 'SEO_ONPAGE_TIER')
RUN_NAME = 'seo_optimization cli'
MISSING_MODEL_KEY_FOR_CONTENT_WRITER_MESSAGE = 'OPENROUTER_API_KEY is not set (.env); the content writer needs a model.'


def parse_args(argv=None):
    parser = argparse.ArgumentParser(prog='python -m seo_agents.seo_optimization')
    parser.add_argument('reports_dir', help='seo_reports/ folder (or its site_model/ folder)')
    parser.add_argument('--out', help='output folder (default: <seo_reports>/onpage)')
    parser.add_argument('--site-url', help='canonical origin, e.g. https://www.example.com (default: final URL from the JSON)')
    parser.add_argument('--pages', nargs='*', help='limit to these page ids or URLs')
    parser.add_argument('--run-date', help='ISO date used for freshness/dateModified (default: today)')
    parser.add_argument('--publish', action='store_true', help='commit seo_reports/onpage and push the current branch')
    return parser.parse_args(argv)


def main(argv=None):
    args = parse_args(argv)
    load_env_files()
    drop_blank_env(names=MODEL_SETTINGS)
    with exit_on_error(ConfigurationError):
        EnvironmentVerifier().require('OPENROUTER_API_KEY', MISSING_MODEL_KEY_FOR_CONTENT_WRITER_MESSAGE)

    from seo_agents.agent_observability.agent_run_observability import AgentRunObservability
    from seo_agents.seo_optimization.seo_optimization_workflow import SeoOptimizationWorkflow
    run_attributes = {'reports_dir': str(args.reports_dir), 'site_url': args.site_url}
    with AgentRunObservability().observed_run(RUN_NAME, phase='cli', attributes=run_attributes):
        state = SeoOptimizationWorkflow().run(args.reports_dir, out_dir=args.out, site_url=args.site_url,
                                              run_date=args.run_date, only_pages=args.pages)
    written = state.get('written') or {}
    log('onpage output: ' + str(written.get('out_dir')))
    if args.publish:
        from seo_agents.seo_optimization.optimization_report_output.onpage_reports_git_publisher import (OnpageReportsGitPublisher)
        log('published: ' + OnpageReportsGitPublisher().publish(written['out_dir']))


if __name__ == '__main__':
    main()
