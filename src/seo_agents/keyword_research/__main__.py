"""CLI for step 4 (keyword research): python -m seo_agents.keyword_research <seo_reports dir> [--country US --location-code 2840 --language en]
        [--competitor domain ...] [--pages ID|URL ...] [--max-iterations N] [--out DIR] [--site-url URL]

Writes <seo_reports>/keywords/ (keyword_research.csv, keyword_map.json, pages/, summary.json, summary.md).
Needs OPENROUTER_API_KEY (generator). Provider credentials (DataForSEO, Google Ads, GSC) and TYPESAFE_API_KEY (Jev)
are optional: without them the run is degraded and data-dependent keywords end up as `review`.

The workflow runs inside one observed run (agent_observability), so this single-stage run also writes an agent run
folder (and a Langfuse trace when Langfuse is configured).
"""

import argparse

from seo_agents.shared.config.environment_settings import drop_blank_env, load_env_files
from seo_agents.shared.errors.error_reporting import exit_on_error
from seo_agents.shared.workflow_support.step_logger import log

RUN_NAME = 'keyword_research cli'


def parse_args(argv=None):
    parser = argparse.ArgumentParser(prog='python -m seo_agents.keyword_research')
    parser.add_argument('reports_dir', help='seo_reports/ folder (or its site_model/ folder)')
    parser.add_argument('--out', help='output folder (default: <seo_reports>/keywords)')
    parser.add_argument('--site-url', help='canonical origin, e.g. https://www.example.com (default: from the JSON)')
    parser.add_argument('--country', help='ISO-3166 alpha-2 market (default SEO_KEYWORD_COUNTRY or US)')
    parser.add_argument('--location-code', type=int, help='DataForSEO / Google Ads geo id (default 2840 = United States)')
    parser.add_argument('--language', help='language code (default SEO_KEYWORD_LANGUAGE or en)')
    parser.add_argument('--competitor', nargs='*', default=[], help='known competitor domains (merged into the profile)')
    parser.add_argument('--pages', nargs='*', help='limit to these page ids or URLs')
    parser.add_argument('--max-iterations', type=int, help='generate -> judge iterations per page (default 4)')
    return parser.parse_args(argv)


def main(argv=None):
    args = parse_args(argv)
    load_env_files()
    drop_blank_env(names=('SEO_ONPAGE_TIER',), prefixes=('OPENROUTER_', 'SEO_KEYWORD_'))
    from seo_agents.agent_observability.agent_run_observability import AgentRunObservability
    from seo_agents.keyword_research.keyword_research_settings import KeywordResearchConfigError, market_from
    from seo_agents.keyword_research.keyword_research_workflow import KeywordResearchWorkflow
    run_attributes = {'reports_dir': str(args.reports_dir), 'site_url': args.site_url}
    with exit_on_error(KeywordResearchConfigError), \
            AgentRunObservability().observed_run(RUN_NAME, phase='cli', attributes=run_attributes):
        state = KeywordResearchWorkflow().run(
            args.reports_dir, out_dir=args.out, site_url=args.site_url, only_pages=args.pages, competitors=args.competitor,
            market=market_from(args.country, args.location_code, args.language), max_iterations=args.max_iterations)
    written = state.get('written') or {}
    summary = written.get('summary') or {}
    log('keyword research output: ' + str(written.get('out_dir')) + f" ({summary.get('pages_complete', 0)} complete, "
        f"{summary.get('pages_partial', 0)} partial pages; providers: {', '.join(summary.get('providers_available') or []) or 'none'})")


if __name__ == '__main__':
    main()
