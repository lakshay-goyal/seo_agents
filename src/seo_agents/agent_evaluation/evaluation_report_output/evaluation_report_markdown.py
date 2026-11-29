"""EvaluationReportMarkdown: an EvaluationReport as a page a person reads top to bottom.

    # Agent evaluation report        the verdict line: PASSED / FAILED, overall score, how many passed / failed / ...
    ## Evaluators                    one table row per evaluator: outcome, score, method, stage, summary
    ## Failed evaluators             each failed evaluator in detail: findings with their evidence, suggestions
    ## Notes from passed evaluators  findings of evaluators that passed (failures that stayed inside a budget)
    ## Evaluators that crashed       evaluators whose own code raised (outcome `error`)
    ## Skipped evaluators            what did not run, and why
    ## Run summary                   the facts of the run (RunSummaryBuilder)
    ## Improvement plan              the LLM advisor's reading of all results, when there is one

Two kinds of text arrive here that this class does not control: summaries and evidence taken from the run (they can
hold '|', backticks and newlines), and the improvement plan, a dict written by a model (any shape). Both are rendered
defensively: table cells and bullets are flattened to one line with '|' escaped, and the plan is walked as nested
bullets whatever it contains.

    EvaluationReportMarkdown().render(report)   -> str
"""

import json

from seo_agents.agent_evaluation.evaluation_domain_models import (OUTCOME_ERROR, OUTCOME_FAILED, OUTCOME_PASSED,
                                                                  OUTCOME_SKIPPED)

TABLE_CELL_CHARS = 220
EVIDENCE_CHARS = 400
DEEPEST_NESTING = 6   # of the improvement plan and the run summary; deeper values are printed as one JSON line


class EvaluationReportMarkdown:
    """Renders the report; every `*_lines` method returns the lines of one section (empty when it has nothing)."""

    def render(self, report):
        sections = (self.verdict_lines(report), self.evaluator_table_lines(report),
                    self.failed_evaluator_lines(report), self.passed_evaluator_note_lines(report),
                    self.crashed_evaluator_lines(report), self.skipped_evaluator_lines(report),
                    self.run_summary_lines(report), self.improvement_plan_lines(report))
        return '\n\n'.join('\n'.join(lines) for lines in sections if lines) + '\n'

    # ------------------------------------------------------------------ sections
    def verdict_lines(self, report):
        counts = report.outcome_counts
        score = 'no evaluator produced a score' if report.overall_score is None else str(report.overall_score)
        return ['# Agent evaluation report', '',
                'Run `' + self.one_line(report.run_id) + '`, evaluated ' + self.one_line(report.generated_at) + '.', '',
                '**Verdict: ' + ('PASSED' if report.all_passed else 'FAILED') + '**. Overall score: ' + score
                + ' (0 = worst, 1 = best). ' + ', '.join(str(count) + ' ' + outcome for outcome, count in counts.items())
                + '.']

    def evaluator_table_lines(self, report):
        lines = ['## Evaluators', '', '| Evaluator | Outcome | Score | Method | Stage | Summary |',
                 '| --- | --- | --- | --- | --- | --- |']
        for result in report.results:
            cells = (result.evaluator, result.outcome, '' if result.score is None else result.score, result.method,
                     result.stage, result.summary)
            lines.append('| ' + ' | '.join(self.table_cell(cell) for cell in cells) + ' |')
        return lines

    def failed_evaluator_lines(self, report):
        failed = report.results_with_outcome(OUTCOME_FAILED)
        if not failed:
            return []
        lines = ['## Failed evaluators']
        for result in failed:
            lines += ['', '### ' + self.one_line(result.evaluator) + ' (score ' + str(result.score) + ')', '',
                      self.one_line(result.summary)]
            if result.findings:
                lines += ['', 'Findings:'] + [line for finding in result.findings for line in self.finding_lines(finding)]
            if result.suggestions:
                lines += ['', 'Suggestions:'] + ['- ' + self.one_line(suggestion) for suggestion in result.suggestions]
        return lines

    def passed_evaluator_note_lines(self, report):
        with_notes = [result for result in report.results_with_outcome(OUTCOME_PASSED) if result.findings]
        if not with_notes:
            return []
        lines = ['## Notes from passed evaluators']
        for result in with_notes:
            lines += ['', '**' + self.one_line(result.evaluator) + '**: ' + self.one_line(result.summary), '']
            lines += [line for finding in result.findings for line in self.finding_lines(finding)]
        return lines

    def crashed_evaluator_lines(self, report):
        crashed = report.results_with_outcome(OUTCOME_ERROR)
        if not crashed:
            return []
        return ['## Evaluators that crashed', '', 'These say nothing about the agent: the evaluator itself is broken.',
                ''] + ['- **' + self.one_line(result.evaluator) + '**: ' + self.one_line(result.summary)
                       for result in crashed]

    def skipped_evaluator_lines(self, report):
        skipped = report.results_with_outcome(OUTCOME_SKIPPED)
        if not skipped:
            return []
        return ['## Skipped evaluators', ''] + ['- **' + self.one_line(result.evaluator) + '**: '
                                                + self.one_line(result.summary) for result in skipped]

    def run_summary_lines(self, report):
        if not report.run_summary:
            return []
        return ['## Run summary', ''] + self.nested_bullet_lines(report.run_summary)

    def improvement_plan_lines(self, report):
        plan = report.improvement_plan
        if plan is None or plan == {}:
            return []
        if isinstance(plan, dict) and set(plan) == {'skipped'}:
            return ['## Improvement plan', '', 'Not written: ' + self.one_line(plan['skipped']) + '.']
        return ['## Improvement plan', ''] + self.nested_bullet_lines(plan)

    # ------------------------------------------------------------------ pieces
    def finding_lines(self, finding):
        severity, message, evidence, suggestion = (self.finding_field(finding, name)
                                                   for name in ('severity', 'message', 'evidence', 'suggestion'))
        lines = ['- [' + self.one_line(severity) + '] ' + self.one_line(message)]
        if evidence not in (None, '', [], {}):
            lines.append('  - evidence: `' + self.one_line(evidence, EVIDENCE_CHARS).replace('`', "'") + '`')
        if suggestion:
            lines.append('  - suggestion: ' + self.one_line(suggestion))
        return lines

    @staticmethod
    def finding_field(finding, name):
        """A field of an EvaluationFinding; an evaluator that handed over a plain dict (or a string) is tolerated."""
        if isinstance(finding, dict):
            return finding.get(name)
        return getattr(finding, name, finding if name == 'message' else None)

    def nested_bullet_lines(self, value, depth=0):
        """Any JSON-like value as an indented bullet list: a dict gives '- **key**: value' lines, a list gives one
        bullet per item, and anything nested goes one level deeper. A list item that is a small flat dict (a table
        row such as {'name': 'clone', 'status': 'ok'}) stays on one line: 'name: clone, status: ok'."""
        indent = '  ' * depth
        if depth >= DEEPEST_NESTING or not isinstance(value, (dict, list, tuple)):
            return [indent + '- ' + self.one_line(value, EVIDENCE_CHARS)]
        lines = []
        items = value.items() if isinstance(value, dict) else ((None, item) for item in value)
        for key, item in items:
            label = '' if key is None else '**' + self.one_line(key) + '**:'
            if key is None and self.is_flat_dict(item):
                lines.append(indent + '- ' + ', '.join(self.one_line(name) + ': ' + self.one_line(cell, TABLE_CELL_CHARS)
                                                       for name, cell in item.items()))
            elif isinstance(item, (dict, list, tuple)) and item:
                lines.append(indent + '- ' + (label or 'item:'))
                lines += self.nested_bullet_lines(item, depth + 1)
            else:
                lines.append(indent + '- ' + (label + ' ' if label else '') + self.one_line(item, EVIDENCE_CHARS))
        return lines

    @staticmethod
    def is_flat_dict(value):
        return isinstance(value, dict) and bool(value) and not any(
            isinstance(cell, (dict, list, tuple)) for cell in value.values())

    def table_cell(self, value):
        """One line, cut to the cell width, with '|' escaped: an unescaped pipe would start a new column."""
        return self.one_line(value, TABLE_CELL_CHARS).replace('|', '\\|')

    @staticmethod
    def one_line(value, limit=None):
        """Any value as text on one line (dicts and lists as JSON); cut to `limit` characters when given."""
        if value is None or value == [] or value == {}:
            text = 'none'
        elif isinstance(value, str):
            text = value
        else:
            text = json.dumps(value, ensure_ascii=False, default=str)
        text = ' '.join(text.split())
        return text if limit is None or len(text) <= limit else text[:limit] + '...'
