"""ReportBundleIntegrityEvaluator: is the bundle the publish phase will commit complete and clean?

Step 7 (report_publishing/report_bundle_writer.py) collects the report files into ONE JSON:
{github_url, sha, files: {'seo_reports/<path>': text}, excluded: {'seo_reports/<path>': size}, summary, reports}.
The publish phase commits exactly `files` to the client's repository, so this is the last moment to notice that
something is missing, or that something is in it that must not be. Checked:

    the bundle         parses, holds at least one file, and describes this run's repository and commit
    each file name     is a relative path under seo_reports/ (no '..', no machine-local absolute path), contains no
                       secret, and is not a run-log or evaluation artifact (those describe the run, not the site)
    each file          exists in seo_reports/ on disk (the bundle lists nothing that was never written)
    nothing lost       every report file on disk in a bundled folder is either in `files` or accounted for in
                       `excluded` (left out because of the commit budget), and each stage that succeeded and wrote
                       files has at least one of them in the bundle

File CONTENTS are scanned by report_secret_and_path_leak_scan.

Skipped when the bundle step failed or never ran, or when the bundle file cannot be reached from where the
evaluation runs (it lives in the sandbox container, outside seo_reports/).
"""

from seo_agents.agent_evaluation.evaluation_domain_models import SEVERITY_CRITICAL
from seo_agents.agent_evaluation.report_output_evaluators.base_report_output_evaluator import ReportOutputEvaluator
from seo_agents.agent_evaluation.report_output_evaluators.local_path_patterns import is_local_absolute_path
from seo_agents.agent_evaluation.report_output_evaluators.report_evaluator_helpers import (CheckTally, as_dict, counted,
                                                                                           load_report_bundle,
                                                                                           short_text)
from seo_agents.agent_evaluation.report_output_evaluators.report_file_locations import (BUNDLE_PATH_PREFIX,
                                                                                        BUNDLED_REPORT_FOLDERS,
                                                                                        KEYWORDS_FOLDER, OFFPAGE_FOLDER,
                                                                                        ONPAGE_FOLDER,
                                                                                        RUN_ARTIFACT_FILE_NAMES,
                                                                                        RUN_ARTIFACT_FOLDER_NAME,
                                                                                        SITE_MODEL_FOLDER, STEP_BUNDLE,
                                                                                        STEP_EXPLORE, STEP_KEYWORDS,
                                                                                        STEP_OFFPAGE, STEP_ONPAGE)
from seo_agents.shared.observability.secret_redactor import SecretRedactor

# The bundle writer skips files that are not UTF-8 text (report_bundle_writer.directory_files); these are the
# extensions the stages write as text.
TEXT_REPORT_SUFFIXES = ('.json', '.md', '.csv', '.html', '.txt', '.eml')
STEP_OF_FOLDER = {SITE_MODEL_FOLDER: STEP_EXPLORE, KEYWORDS_FOLDER: STEP_KEYWORDS, ONPAGE_FOLDER: STEP_ONPAGE,
                  OFFPAGE_FOLDER: STEP_OFFPAGE}


class ReportBundleIntegrityEvaluator(ReportOutputEvaluator):
    name = 'report_bundle_integrity'
    stage = STEP_BUNDLE
    pipeline_step = STEP_BUNDLE
    output_folder = ''
    how_to_fix = ('The bundle is built by ReportBundleWriter (report_publishing/report_bundle_writer.py) from the folders '
                  'in the pipeline state; compare `files` and `excluded` in the bundle with seo_reports/ on disk.')
    description = ('The bundle lists only files that exist, under seo_reports/, with clean names; accounts for every '
                   'report file it leaves out; and contains no run-log or evaluation artifacts.')

    def __init__(self, settings=None, secret_redactor=None):
        """secret_redactor: finds credentials in file names (default: SecretRedactor() over the environment)."""
        super().__init__(settings)
        self.secret_redactor = secret_redactor or SecretRedactor()

    def not_applicable_reason(self, run):
        step = run.pipeline_step(STEP_BUNDLE)
        if step is not None and not step.succeeded:
            return "pipeline step 'bundle' did not succeed (the trajectory evaluators report it)"
        return load_report_bundle(run)[1]

    def evaluate(self, run):
        tally = CheckTally()
        bundle = load_report_bundle(run)[0]
        files, excluded = as_dict(bundle.get('files')), as_dict(bundle.get('excluded'))
        tally.check(bool(files), 'the bundle holds no files: the reports PR would be empty', evidence='files',
                    severity=SEVERITY_CRITICAL,
                    suggestion='Check ReportBundleWriter.report_files: the stage folders it was given (site_model_dir, '
                               'keywords_dir, onpage_dir, offpage_dir) decide what is collected.')
        self.check_describes_this_run(run, tally, bundle)
        for path in files:
            self.check_file_name(tally, path)
        for path in list(files) + list(excluded):
            self.check_file_exists(run, tally, path)
        self.check_nothing_lost(run, tally, set(files) | set(excluded))
        details = {'files': len(files), 'excluded': len(excluded)}
        return self.verdict(
            tally, details=details,
            passed_summary=('the bundle is complete and clean: ' + counted(len(files), 'file') + ' to commit, '
                            + str(len(excluded)) + ' left out and accounted for'),
            failed_summary=(counted(tally.failed, 'bundle check') + ' failed (' + counted(len(files), 'file')
                            + ' in the bundle)'))

    @staticmethod
    def check_describes_this_run(run, tally, bundle):
        """The publish phase refuses a bundle of another repository; a wrong commit would mislabel the PR branch."""
        for bundle_key, state_key in (('github_url', 'github_url'), ('sha', 'commit_sha')):
            expected = run.pipeline_state.get(state_key)
            if expected:
                tally.check(bundle.get(bundle_key) == expected, 'the bundle `' + bundle_key + '` is '
                            + short_text(bundle.get(bundle_key), 80) + ', this run analysed ' + short_text(expected, 80),
                            evidence={'bundle': bundle.get(bundle_key), 'pipeline_state': expected})

    def shown(self, path):
        """A bundle file name as it may be printed: a secret inside it is replaced."""
        return short_text(self.secret_redactor.redact_text(path), 200)

    def check_file_name(self, tally, path):
        """One item per bundled file name: it is safe to commit under that name."""
        parts = path.replace('\\', '/').split('/')
        problems = []
        if not path.startswith(BUNDLE_PATH_PREFIX):
            problems.append('is not under ' + BUNDLE_PATH_PREFIX)
        if is_local_absolute_path(path) or '..' in parts:
            problems.append('is an absolute or parent-relative path')
        if self.secret_redactor.contains_secret(path):
            problems.append('contains a secret')
        if parts[-1] in RUN_ARTIFACT_FILE_NAMES or RUN_ARTIFACT_FOLDER_NAME in parts[:-1]:
            problems.append('is a run-log / evaluation artifact, not a report about the site')
        tally.check(not problems, 'bundled file ' + self.shown(path) + ' ' + '; '.join(problems),
                    evidence={'bundle_file': self.shown(path)}, severity=SEVERITY_CRITICAL,
                    suggestion='Only report files under seo_reports/ belong in the bundle. If the run log folder '
                               '(SEO_RUN_LOG_DIR) is inside a report folder, move it out.')

    def check_file_exists(self, run, tally, path):
        """One item per listed file (committed or excluded): it exists in seo_reports/ on disk."""
        if run.reports_dir is None or not path.startswith(BUNDLE_PATH_PREFIX):
            return
        relative_path = path[len(BUNDLE_PATH_PREFIX):]
        tally.check(run.report_exists(relative_path),
                    'the bundle lists ' + self.shown(path) + ', which does not exist in the reports folder',
                    evidence={'bundle_file': self.shown(path)},
                    suggestion='The bundle and the reports folder disagree: a file was removed after the bundle was '
                               'written, or the bundle belongs to another run.')

    @staticmethod
    def check_nothing_lost(run, tally, accounted):
        """One item per bundled folder: every text report in it is committed or listed in `excluded`; and a stage
        that succeeded and wrote files has at least one of them in the bundle."""
        if run.reports_dir is None:
            return
        for folder in BUNDLED_REPORT_FOLDERS:
            on_disk = [BUNDLE_PATH_PREFIX + path for path in run.report_files(folder + '/**/*')
                       if path.endswith(TEXT_REPORT_SUFFIXES)]
            in_bundle = any(path.startswith(BUNDLE_PATH_PREFIX + folder + '/') for path in accounted)
            step = run.pipeline_step(STEP_OF_FOLDER.get(folder, STEP_EXPLORE))
            if not in_bundle and not (on_disk and step is not None and step.succeeded):
                continue   # a folder that was not bundled because its stage failed or wrote nothing
            unaccounted = sorted(path for path in on_disk if path not in accounted)
            tally.check(not unaccounted, counted(len(unaccounted), 'report file') + ' of ' + folder + '/ is neither in the '
                        'bundle nor listed in `excluded`: ' + ', '.join(unaccounted[:3]),
                        evidence={'folder': folder, 'unaccounted': unaccounted[:10]},
                        suggestion='Every report must be committed or reported as excluded (commit_budget_planner.py); '
                                   'a silently dropped file is missing from the PR without a trace.')
