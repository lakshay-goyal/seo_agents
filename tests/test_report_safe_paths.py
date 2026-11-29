"""No report holds a machine-local absolute path: path_for_report() and the three places that write a location
into a report (repo_context.json; onpage/index.json and offpage/summary.json are checked in their stage tests)."""

from pathlib import Path
import tempfile
import unittest

from seo_agents.codebase_exploration.codebase_exploration_workflow import CodebaseExplorationWorkflow
from seo_agents.shared.workflow_support.report_safe_paths import OUTSIDE_THE_REPOSITORY, path_for_report


class PathForReportTests(unittest.TestCase):
    def setUp(self):
        self.repository = Path(tempfile.mkdtemp()) / 'site'
        (self.repository / 'seo_reports' / 'site_model').mkdir(parents=True)

    def test_path_inside_the_repository_is_written_relative_to_it(self):
        inside = self.repository / 'seo_reports' / 'site_model'
        self.assertEqual(path_for_report(inside, self.repository), 'seo_reports/site_model')
        self.assertEqual(path_for_report(str(inside / 'index.json'), str(self.repository)),
                         'seo_reports/site_model/index.json')
        self.assertEqual(path_for_report(self.repository, self.repository), '.')

    def test_path_outside_the_repository_keeps_only_its_file_name(self):
        outside = self.repository.parent / 'private' / 'ledger.json'
        self.assertEqual(path_for_report(outside, self.repository), OUTSIDE_THE_REPOSITORY + '/ledger.json')
        self.assertNotIn(str(self.repository.parent), path_for_report(outside, self.repository))

    def test_resolved_and_unresolved_forms_of_one_folder_match(self):
        # /tmp is a symbolic link on macOS: one argument may arrive resolved and the other not.
        self.assertEqual(path_for_report((self.repository / 'seo_reports').resolve(), self.repository), 'seo_reports')
        self.assertEqual(path_for_report(self.repository / 'seo_reports', self.repository.resolve()), 'seo_reports')

    def test_missing_path_stays_none(self):
        self.assertIsNone(path_for_report(None, self.repository))
        self.assertIsNone(path_for_report('', self.repository))


class FakeSiteModelBuilder:
    def build(self, root, **arguments):
        return {'pages': {'p_1': {}}, 'site': {'framework': {'primary': 'vite'}}}


class RepoContextSiteModelLocationTests(unittest.TestCase):
    def site_model_entry(self, repository, **workflow_arguments):
        workflow = CodebaseExplorationWorkflow(repo_path=repository, site_model_builder=FakeSiteModelBuilder(),
                                               **workflow_arguments)
        update = workflow.build_site_model({'snapshot': None, 'results': {}, 'repo_context': {}})
        return update['repo_context']['site_model'], update['site_model_dir']

    def test_repo_context_names_the_site_model_relative_to_the_repository(self):
        repository = Path(tempfile.mkdtemp()) / 'site'
        entry, site_model_dir = self.site_model_entry(repository)
        self.assertEqual(entry['directory'], 'seo_reports/site_model')
        self.assertEqual(site_model_dir, str(repository / 'seo_reports' / 'site_model'))   # the run keeps the real path

    def test_site_model_written_elsewhere_does_not_reveal_where(self):
        repository, elsewhere = Path(tempfile.mkdtemp()) / 'site', Path(tempfile.mkdtemp()) / 'model'
        entry, _ = self.site_model_entry(repository, site_model_dir=elsewhere)
        self.assertEqual(entry['directory'], OUTSIDE_THE_REPOSITORY + '/model')


if __name__ == '__main__':
    unittest.main()
