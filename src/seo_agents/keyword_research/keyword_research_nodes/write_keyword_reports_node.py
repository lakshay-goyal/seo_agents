"""WriteKeywordReportsNode ('write'): outer graph step 6, write seo_reports/keywords/ with the injected
KeywordReportWriter.

Adds the run's costs (workflow.costs()), the judge's filters (workflow.judge_filters()) and the generation timestamp
to the state before writing. Costs and filters are optional component features (keyword_report_metadata_types.ReportsCosts and
keyword_report_metadata_types.ReportsJudgeFilters); a component without them contributes nothing. See KeywordResearchWorkflow.
"""

from __future__ import annotations

from seo_agents.shared.workflow_support.utc_timestamp import utc_now_iso_with_offset
from seo_agents.shared.workflow_support.step_logger import log


class WriteKeywordReportsNode:
    """Node: write seo_reports/keywords/."""

    name = 'write'

    def __init__(self, workflow, keyword_report_writer):
        """workflow: gives costs() and judge_filters(); keyword_report_writer: the KeywordReportWriter."""
        self.workflow = workflow
        self.keyword_report_writer = keyword_report_writer

    def __call__(self, state):
        state = {**state, 'costs': self.workflow.costs(), 'judge_filters': self.workflow.judge_filters(),
                 'generated_at': utc_now_iso_with_offset()}
        written = self.keyword_report_writer.write(state['out_dir'], state)
        log('keyword research: wrote ' + str(len(written['files'])) + ' files to ' + written['out_dir'])
        return {'written': written, 'costs': state['costs'], 'judge_filters': state['judge_filters'],
                'generated_at': state['generated_at']}
