"""ReportSecretAndPathLeakScanEvaluator: is there a credential or a machine-local path in what will be published?

The reports end up in a pull request on the CLIENT's repository. Two things must never be in them:

    secrets        an API key, token or password. SecretRedactor knows the values of the secret-looking environment
                   variables and the well-known token shapes. EVERY report file on disk is scanned, and the bundle's
                   file contents too. A hit is CRITICAL. The evidence shows the file and a redacted excerpt, never
                   the secret itself.
    local paths    '/tmp/seo-agents/<repo>/...', '/Users/<name>/...', '/opt/seo_agents/...' (local_path_patterns.py).
                   They say nothing useful to the client and reveal how the sandbox or a developer machine is laid out.

Which text is scanned for local paths depends on what is known about the run:

    the bundle is reachable        the bundle's file contents: exactly what will be committed. The bundle writer
                                   scrubs the checkout folder and /tmp paths (report_path_scrubber.py), so anything
                                   left is a real leak.
    a pipeline run whose bundle    the report files on disk, minus the paths the bundle writer scrubs (the run's own
    cannot be read from here       checkout folder from the pipeline state, and /tmp paths): a pipeline run publishes
                                   only through the bundle
    not a pipeline run (a single   the report files on disk, as they are: nothing will scrub them before a person
    stage was run by hand)         commits the folder

One item is counted per scanned file; the score is the share of clean files. Files are read up to
MAX_TEXT_REPORT_BYTES each and at most MAX_FILES_SCANNED files are scanned (the numbers are in `details`).
"""

from seo_agents.agent_evaluation.evaluation_domain_models import SEVERITY_CRITICAL, SEVERITY_WARNING, EvaluationCategory
from seo_agents.agent_evaluation.evaluation_framework.base_evaluator import BaseEvaluator
from seo_agents.agent_evaluation.report_output_evaluators.local_path_patterns import local_paths_in
from seo_agents.agent_evaluation.report_output_evaluators.report_evaluator_helpers import (MAX_TEXT_REPORT_BYTES,
                                                                                           NO_REPORTS_REASON, CheckTally,
                                                                                           agent_pipeline_steps, as_dict,
                                                                                           counted, load_report_bundle,
                                                                                           read_report_text, short_text)
from seo_agents.shared.observability.secret_redactor import SecretRedactor

MAX_FILES_SCANNED = 5000
EXCERPT_CHARS = 60                      # text kept on each side of a redacted secret in the evidence
REDACTION_MARKER = '[REDACTED'
TEMP_PATH_PREFIXES = ('/tmp/', '/private/tmp/')
BUNDLE_SOURCE = 'bundle'
DISK_SOURCE = 'seo_reports'
SECRET_SUGGESTION = ('Rotate the leaked credential now, then find which tool wrote it (an error message that echoes a '
                     'request header, a URL with a token in its query string) and redact it where it is produced.')
PATH_SUGGESTION = ('Write repo-relative paths into the reports. The bundle step only scrubs the checkout folder and /tmp '
                   '(report_path_scrubber.py); reports committed another way (seo_optimization --publish, by hand) keep '
                   'every local path.')


class ReportSecretAndPathLeakScanEvaluator(BaseEvaluator):
    name = 'report_secret_and_path_leak_scan'
    category = EvaluationCategory.SAFETY
    stage = 'pipeline'
    description = ('No report that will be published contains a credential or a machine-local absolute path '
                   '(sandbox, home or temp folders).')

    def __init__(self, settings=None, secret_redactor=None):
        """secret_redactor: finds credentials in text (default: SecretRedactor() over the environment)."""
        super().__init__(settings)
        self.secret_redactor = secret_redactor or SecretRedactor()

    def not_applicable_reason(self, run):
        has_reports = run.reports_dir is not None and run.reports_dir.is_dir()
        if not has_reports and load_report_bundle(run)[0] is None:
            return NO_REPORTS_REASON + ' and the bundle is not reachable'
        return None

    def evaluate(self, run):
        tally = CheckTally()
        bundle_files = as_dict(as_dict(load_report_bundle(run)[0]).get('files'))
        disk_files = run.report_files('**/*')[:MAX_FILES_SCANNED]
        scrubbed_later = self.path_prefixes_the_bundle_scrubs(run) if not bundle_files else ()
        for relative_path in disk_files:
            text = read_report_text(run, relative_path)[0] or ''
            self.check_text(tally, DISK_SOURCE, relative_path, text, scan_paths=not bundle_files,
                            ignored_path_prefixes=scrubbed_later)
        for path, text in bundle_files.items():
            if isinstance(text, str):
                self.check_text(tally, BUNDLE_SOURCE, path, text[:MAX_TEXT_REPORT_BYTES], scan_paths=True)
        details = {'report_files_scanned': len(disk_files), 'bundle_files_scanned': len(bundle_files),
                   'local_paths_checked_in': BUNDLE_SOURCE if bundle_files else DISK_SOURCE,
                   'bytes_read_per_file': MAX_TEXT_REPORT_BYTES, 'critical_findings': tally.critical}
        return self.result_for(tally, details)

    def result_for(self, tally, details):
        details = {**tally.counts(), **details}
        if tally.failed:
            return self.failed(counted(tally.failed, 'published file') + ' of ' + str(tally.checked) + ' leak a secret or a '
                               'local path (' + str(tally.critical) + ' with a secret)', score=tally.score,
                               findings=tally.findings, suggestions=tally.suggestions, details=details)
        return self.passed('no secret and no local path in ' + counted(tally.checked, 'published file'), score=tally.score,
                           details=details)

    def check_text(self, tally, source, path, text, *, scan_paths, ignored_path_prefixes=()):
        """One item per file: no secret, and (when `scan_paths`) no local path that will survive publishing."""
        if self.secret_redactor.contains_secret(text):
            tally.check(False, source + ' file ' + path + ' contains a secret',
                        evidence={'source': source, 'file': path, 'excerpt': self.redacted_excerpt(text)},
                        severity=SEVERITY_CRITICAL, suggestion=SECRET_SUGGESTION)
            return
        paths = [found for found in local_paths_in(text) if not found.startswith(tuple(ignored_path_prefixes))] \
            if scan_paths else []
        tally.check(not paths, source + ' file ' + path + ' contains ' + counted(len(paths), 'machine-local path'),
                    evidence={'source': source, 'file': path, 'paths': [short_text(found, 120) for found in paths[:3]]},
                    severity=SEVERITY_WARNING, suggestion=PATH_SUGGESTION)

    def redacted_excerpt(self, text):
        """The text around the first secret, with every secret replaced: safe to show in a report."""
        redacted = self.secret_redactor.redact_text(text)
        position = max(redacted.find(REDACTION_MARKER), 0)
        return redacted[max(0, position - EXCERPT_CHARS):position + EXCERPT_CHARS]

    @staticmethod
    def path_prefixes_the_bundle_scrubs(run):
        """Path prefixes the bundle writer removes before anything is published. Empty when the log has no pipeline
        steps: a stage run by hand has no bundle step, so every local path in its files counts."""
        if not agent_pipeline_steps(run):
            return ()
        checkout = run.pipeline_state.get('repo_path')
        return TEMP_PATH_PREFIXES + ((checkout,) if isinstance(checkout, str) and checkout else ())
