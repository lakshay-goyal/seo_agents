"""EvaluationReportWriter: save an EvaluationReport as two files in the run folder.

    <out_dir>/evaluation_report.json    everything, for programs (report.to_json_dict()): CI gates, dashboards,
                                        comparing two runs
    <out_dir>/evaluation_report.md      the same content for a person (EvaluationReportMarkdown)

Evidence inside findings comes from the run and may hold values JSON cannot represent (a Path, a set); those are
written as their string form instead of failing the whole report.

    EvaluationReportWriter().write(report, out_dir)   -> {'report_path': str, 'markdown_path': str}
"""

import json
from pathlib import Path

from seo_agents.agent_evaluation.evaluation_report_output.evaluation_report_markdown import EvaluationReportMarkdown

REPORT_JSON_FILE_NAME = 'evaluation_report.json'
REPORT_MARKDOWN_FILE_NAME = 'evaluation_report.md'


class EvaluationReportWriter:
    """Writes the JSON and the Markdown report."""

    def __init__(self, markdown=None):
        self.markdown = markdown or EvaluationReportMarkdown()

    def write(self, report, out_dir):
        out_dir = Path(out_dir)
        out_dir.mkdir(parents=True, exist_ok=True)
        report_path = out_dir / REPORT_JSON_FILE_NAME
        markdown_path = out_dir / REPORT_MARKDOWN_FILE_NAME
        report_path.write_text(json.dumps(report.to_json_dict(), indent=2, ensure_ascii=False, default=str) + '\n',
                               encoding='utf-8')
        markdown_path.write_text(self.markdown.render(report), encoding='utf-8')
        return {'report_path': str(report_path), 'markdown_path': str(markdown_path)}
