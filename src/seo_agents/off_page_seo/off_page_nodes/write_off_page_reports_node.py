"""WriteOffPageReportsNode ('write'): write seo_reports/offpage/ (see OffPageReportWriter)."""

from __future__ import annotations

from seo_agents.shared.workflow_support.step_logger import log


class WriteOffPageReportsNode:
    name = 'write'

    def __init__(self, workflow):
        self.workflow = workflow

    def __call__(self, state):
        context = state['context']
        discovery = {'searches': context.search_log, 'unavailable': context.unavailable, 'errors': context.errors,
                     'existing_links_observed': context.existing_links_observed, 'extras': context.extras,
                     'budgets_used': {'search_queries': context.queries_used, 'page_fetches': context.fetches_used,
                                      'link_checks': context.link_checks_used}}
        state = {**state, 'discovery': discovery, 'generated_at': self.workflow.now()}
        written = self.workflow.report_writer.write(state['out_dir'], state)
        log('off-page: wrote ' + str(len(written['files'])) + ' files to ' + written['out_dir'])
        return {'discovery': discovery, 'generated_at': state['generated_at'], 'written': written}
