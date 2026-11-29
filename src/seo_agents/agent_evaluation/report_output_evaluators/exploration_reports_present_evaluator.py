"""ExplorationReportsPresentEvaluator: did step 3 leave behind the files every later step reads?

Keyword research, on-page and off-page all start from seo_reports/site_model/ (index.json, site.json, one file per
page) and repo_context.json; they read them through exploration_report_reader/. When exploration "succeeds" but
finds no pages, every later stage runs on nothing and still reports success. This evaluator makes that loud.

Checked: the index, the site facts and repo_context.json parse; the index lists at least one page; every listed page
has a readable page file; the planner shards under exploration/ parse and the writer recorded no schema or reference
errors about its own output (exploration/manifest.json `validation`).
"""

from seo_agents.agent_evaluation.evaluation_domain_models import SEVERITY_CRITICAL
from seo_agents.agent_evaluation.report_output_evaluators.base_report_output_evaluator import ReportOutputEvaluator
from seo_agents.agent_evaluation.report_output_evaluators.report_evaluator_helpers import (CheckTally, as_dict, as_list,
                                                                                           counted, read_json_object,
                                                                                           short_text, text_of)
from seo_agents.agent_evaluation.report_output_evaluators.report_file_locations import (EXPLORATION_FOLDER,
                                                                                        EXPLORATION_MANIFEST,
                                                                                        EXPLORATION_PLANNER_FILES,
                                                                                        REPO_CONTEXT, SITE_MODEL_FOLDER,
                                                                                        SITE_MODEL_INDEX, SITE_MODEL_SITE,
                                                                                        STEP_EXPLORE)

NO_PAGES_SUGGESTION = ('Exploration discovered no pages. Check the framework detection in site_model/site.json '
                       '(`framework`), pass --site-url so the deployed site is crawled, or --build so the repository is '
                       'built and served; a site whose routes exist only at runtime has no pages in the source.')
RERUN_SUGGESTION = 'Re-run the exploration step; a report that does not parse was cut off while it was written.'


class ExplorationReportsPresentEvaluator(ReportOutputEvaluator):
    name = 'exploration_reports_present'
    stage = STEP_EXPLORE
    pipeline_step = STEP_EXPLORE
    output_folder = SITE_MODEL_FOLDER
    how_to_fix = ('Open the exploration files named in the findings. They are written by site_model_writer.write_model, '
                  'RepoContextWriter and ExplorationWriter (codebase_exploration/exploration_report_writers/).')
    description = ('The exploration files later stages read exist, parse and are not empty: the site model index with '
                   'at least one page, one readable file per page, site.json and repo_context.json.')

    def evaluate(self, run):
        tally = CheckTally()
        index = self.readable_report(run, tally, SITE_MODEL_INDEX)
        self.readable_report(run, tally, SITE_MODEL_SITE)
        self.readable_report(run, tally, REPO_CONTEXT)
        rows = as_list(as_dict(index).get('pages'))
        if index is not None:
            tally.check(bool(rows), SITE_MODEL_INDEX + ' lists no pages: later stages have nothing to work on',
                        evidence=SITE_MODEL_INDEX, severity=SEVERITY_CRITICAL, suggestion=NO_PAGES_SUGGESTION)
        readable_pages = sum(1 for row in rows if self.page_file_is_readable(run, tally, row))
        self.check_planner_shards(run, tally)
        details = {'pages_listed': len(rows), 'page_files_readable': readable_pages}
        return self.verdict(
            tally, details=details,
            passed_summary='the exploration reports are present: ' + counted(len(rows), 'page') + ', every page file readable',
            failed_summary=(counted(tally.failed, 'exploration report check') + ' failed; ' + counted(len(rows), 'page')
                            + ' listed, ' + str(readable_pages) + ' readable'))

    @staticmethod
    def readable_report(run, tally, relative_path):
        """Count one 'this file is a readable JSON object' item; returns the object or None."""
        report, problem = read_json_object(run, relative_path)
        tally.check(problem is None, relative_path + ' is not usable: ' + str(problem), evidence=relative_path,
                    severity=SEVERITY_CRITICAL, suggestion=RERUN_SUGGESTION)
        return report

    @staticmethod
    def page_file_is_readable(run, tally, row):
        """One item per index row: it names a page and that page's file is a readable JSON object."""
        page_id = text_of(as_dict(row).get('id'))
        if not tally.check(bool(page_id), 'a row of ' + SITE_MODEL_INDEX + ' has no page id',
                           evidence=short_text(row, 160)):
            return False
        # exploration_report_reader/exploration_reports_loader.py: row['file'], else 'pages/<id>.json'
        relative_path = SITE_MODEL_FOLDER + '/' + (text_of(row.get('file')) or 'pages/' + page_id + '.json')
        _, problem = read_json_object(run, relative_path)
        return tally.check(problem is None, 'page ' + page_id + ' has no usable page file: ' + str(problem),
                           evidence=relative_path, suggestion=RERUN_SUGGESTION)

    @staticmethod
    def check_planner_shards(run, tally):
        """exploration/ is the small planner view of the same model: when it was written, it must parse and the
        writer must not have recorded errors about its own files."""
        if not run.report_path(EXPLORATION_FOLDER).is_dir():
            tally.note('no ' + EXPLORATION_FOLDER + '/ folder: only the site model was written (later stages can still '
                       'run; the planner view is missing)', evidence=EXPLORATION_FOLDER)
            return
        for relative_path in EXPLORATION_PLANNER_FILES:
            _, problem = read_json_object(run, relative_path)
            tally.check(problem is None, relative_path + ' is not usable: ' + str(problem), evidence=relative_path,
                        suggestion=RERUN_SUGGESTION)
        manifest = as_dict(read_json_object(run, EXPLORATION_MANIFEST)[0])
        validation = as_dict(manifest.get('validation'))
        for key in ('schema_errors', 'ref_errors'):
            errors = as_list(validation.get(key))
            tally.check(not errors, 'the exploration writer recorded ' + counted(len(errors), 'error') + ' in `validation.'
                        + key + '` about its own files', evidence={'file': EXPLORATION_MANIFEST, 'first': errors[:3]},
                        suggestion='Fix the exploration shard that breaks its own JSON Schema / references; the errors are '
                                   'listed in ' + EXPLORATION_MANIFEST + '.')
        lens = as_dict(manifest.get('lens'))
        if lens.get('degraded'):
            tally.note('exploration ran source-only: nothing was served or rendered, so every value is what the source '
                       'declares', evidence={'file': EXPLORATION_MANIFEST, 'lens': lens.get('mode')},
                       suggestion='Pass --site-url (or --build) so pages are measured, not only read from source.')
