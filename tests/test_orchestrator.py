"""The orchestrator runs its eight steps in order, carries state between them, survives optional-step failures and
records every step in the agent run log."""

from contextlib import redirect_stdout
import io
import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import mock

from seo_agents.seo_pipeline import seo_pipeline_orchestrator as orchestrator
from seo_agents.seo_pipeline.seo_pipeline_orchestrator import SeoPipelineOrchestrator
from seo_agents.seo_pipeline.seo_pipeline_state import SeoPipelineState
from seo_agents.report_publishing import report_bundle_writer as report_bundle
from seo_agents.shared.observability.agent_run_event import (EVENT_FINISHED, PIPELINE_STEP_NAMES, STATUS_ERROR, STATUS_OK,
                                                             PointKind, SpanKind)
from seo_agents.shared.observability.agent_run_log_sinks import InMemoryLogSink
from seo_agents.shared.observability.agent_run_logger import AgentRunLogger, reset_agent_run_logger, set_agent_run_logger


def fake_steps(calls, *, keywords_error=None):
    def clone(state):
        calls.append("clone")
        return {"repo_path": "/tmp/repo", "commit_sha": "a" * 40}

    def install(state):
        calls.append("install")
        return {}

    def explore(state):
        calls.append("explore")
        assert state.repo_path == "/tmp/repo"
        return {"reports_dir": "/tmp/repo/seo_reports", "site_model_dir": "/tmp/repo/seo_reports/site_model"}

    def keywords(state):
        calls.append("keywords")
        if keywords_error:
            return {"errors": state.errors + ["keywords: " + keywords_error]}
        return {"keywords_dir": state.reports_dir + "/keywords"}

    def onpage(state):
        calls.append("onpage")
        return {"onpage_dir": state.reports_dir + "/onpage"}

    def offpage(state):
        calls.append("offpage")
        return {"offpage_dir": state.reports_dir + "/offpage"}

    def bundle(state):
        calls.append("bundle")
        return {"bundle_path": "/tmp/bundle.json"}

    return {"clone_repository": clone, "install_dependencies": install, "explore_repository": explore,
            "research_keywords": keywords, "propose_onpage_and_technical_seo_changes": onpage,
            "find_and_track_off_page_opportunities": offpage, "write_report_bundle": bundle}


def as_methods(steps):
    """Turn `step(state)` fakes into methods `step(self, state)` so they can replace the orchestrator's steps."""
    return {name: (lambda step: lambda self, state: step(state))(step) for name, step in steps.items()}


class PipelineOrderTests(unittest.TestCase):
    def run_with(self, steps):
        with mock.patch.multiple(SeoPipelineOrchestrator, **as_methods(steps)):
            return orchestrator.run_pipeline("https://github.com/o/r", build=False, render=False)

    def test_steps_run_in_order_and_share_state(self):
        calls = []
        state = self.run_with(fake_steps(calls))
        self.assertEqual(calls, ["clone", "install", "explore", "keywords", "onpage", "offpage", "bundle"])
        self.assertIsInstance(state, SeoPipelineState)
        self.assertEqual(state.keywords_dir, "/tmp/repo/seo_reports/keywords")
        self.assertEqual(state.onpage_dir, "/tmp/repo/seo_reports/onpage")
        self.assertEqual(state.offpage_dir, "/tmp/repo/seo_reports/offpage")
        self.assertEqual(state.bundle_path, "/tmp/bundle.json")
        self.assertEqual(state.errors, [])

    def test_optional_step_failure_is_recorded_and_run_continues(self):
        calls = []
        state = self.run_with(fake_steps(calls, keywords_error="no API key"))
        self.assertEqual(calls[-3:], ["onpage", "offpage", "bundle"])
        self.assertIsNone(state.keywords_dir)
        self.assertEqual(state.errors, ["keywords: no API key"])

    def test_required_step_failure_stops_the_run(self):
        calls = []
        steps = fake_steps(calls)

        def broken_clone(state):
            raise RuntimeError("clone failed")

        steps["clone_repository"] = broken_clone
        with self.assertRaises(RuntimeError):
            self.run_with(steps)
        self.assertEqual(calls, [])

    def test_real_keyword_step_records_exceptions(self):
        state = SeoPipelineState(github_url="https://github.com/o/r", reports_dir="/nowhere")
        with mock.patch("seo_agents.keyword_research.keyword_research_workflow.KeywordResearchWorkflow.run",
                        side_effect=RuntimeError("boom")):
            changes = SeoPipelineOrchestrator().research_keywords(state)
        self.assertEqual(changes, {"errors": ["keywords: RuntimeError: boom"]})

    def test_real_off_page_step_records_exceptions(self):
        state = SeoPipelineState(github_url="https://github.com/o/r", reports_dir="/nowhere")
        with mock.patch("seo_agents.off_page_seo.off_page_seo_workflow.OffPageSeoWorkflow.run",
                        side_effect=RuntimeError("boom")):
            changes = SeoPipelineOrchestrator().find_and_track_off_page_opportunities(state)
        self.assertEqual(changes, {"errors": ["offpage: RuntimeError: boom"]})


class FakeStageWorkflowFactory:
    """Stands in for SeoStageWorkflowFactory: every step gets a fake workflow (no clone, no network)."""

    def __init__(self, calls):
        self.calls = calls

    def create_repository_cloner(self):
        calls = self.calls

        class Cloner:
            def clone(self, runner, github_url):
                calls.append("clone " + github_url)
                return "/tmp/repo"

            def head_sha(self, runner, repo_path):
                return "c" * 40
        return Cloner()

    def create_command_runner(self):
        return object()

    def create_repository_dependency_installer(self):
        raise AssertionError("install is skipped without --build")

    def create_codebase_exploration_workflow(self, github_url, *, repo_path, site_url, build, render):
        calls = self.calls

        class Exploration:
            def run(self):
                calls.append("explore " + repo_path)
                return {"site_model_dir": repo_path + "/seo_reports/site_model"}
        return Exploration()

    def create_keyword_research_workflow(self):
        class KeywordResearch:
            def run(self, reports_dir):
                raise RuntimeError("no API key")
        return KeywordResearch()

    def create_seo_optimization_workflow(self):
        calls = self.calls

        class SeoOptimization:
            def run(self, reports_dir, site_url=None):
                calls.append("onpage " + reports_dir)
                return {"out_dir": reports_dir + "/onpage"}
        return SeoOptimization()

    def create_off_page_seo_workflow(self):
        calls = self.calls

        class OffPage:
            def run(self, reports_dir, site_url=None):
                calls.append("offpage " + reports_dir)
                return {"out_dir": reports_dir + "/offpage"}
        return OffPage()

    def create_report_bundle_writer(self):
        calls = self.calls

        class BundleWriter:
            def report_files(self, repo_path, **dirs):
                return {}

            def write_bundle(self, github_url, sha, repo_path, files, legacy_reports=None):
                calls.append("bundle " + sha[:4])
                return "/tmp/bundle.json"
        return BundleWriter()


class StageWorkflowFactoryInjectionTests(unittest.TestCase):
    def test_every_step_uses_the_injected_factory(self):
        calls = []
        state = orchestrator.run_pipeline("https://github.com/o/r", build=False, render=False,
                                          stage_workflow_factory=FakeStageWorkflowFactory(calls))
        self.assertEqual(calls, ["clone https://github.com/o/r", "explore /tmp/repo", "onpage /tmp/repo/seo_reports",
                                 "offpage /tmp/repo/seo_reports", "bundle cccc"])
        self.assertEqual(state.errors, ["keywords: RuntimeError: no API key"])
        self.assertEqual(state.bundle_path, "/tmp/bundle.json")


class RecordingEvaluationWorkflow:
    """Stands in for AgentEvaluationWorkflow: remembers what step 8 handed over."""

    def __init__(self, error=None):
        self.error = error
        self.received = None

    def run(self, run_dir, *, reports_dir=None, pipeline_state=None):
        self.received = {"run_dir": run_dir, "reports_dir": reports_dir, "pipeline_state": pipeline_state}
        if self.error:
            raise self.error
        return {"out_dir": str(run_dir) + "/evaluation"}


class EvaluationStepTests(unittest.TestCase):
    """Step 8 evaluates the run only when a run log exists, and never fails the run."""

    def setUp(self):
        self.sink = InMemoryLogSink()
        self.addCleanup(reset_agent_run_logger)

    def start_run_log(self, run_dir="/tmp/seo_agent_runs/run-1"):
        set_agent_run_logger(AgentRunLogger("run-1", [self.sink], run_dir=run_dir))

    def factory_with(self, workflow, calls=None):
        factory = FakeStageWorkflowFactory([] if calls is None else calls)
        factory.create_agent_evaluation_workflow = lambda: workflow
        return factory

    def test_skipped_without_a_run_log(self):
        state = SeoPipelineState(github_url="https://github.com/o/r", reports_dir="/tmp/repo/seo_reports")
        workflow = RecordingEvaluationWorkflow()
        changes = SeoPipelineOrchestrator(self.factory_with(workflow)).evaluate_agent_run(state)
        self.assertEqual(changes, {})
        self.assertIsNone(workflow.received)

    def test_evaluates_the_run_log_and_the_reports(self):
        self.start_run_log()
        state = SeoPipelineState(github_url="https://github.com/o/r", reports_dir="/tmp/repo/seo_reports",
                                 errors=["keywords: RuntimeError: no API key"])
        workflow = RecordingEvaluationWorkflow()
        changes = SeoPipelineOrchestrator(self.factory_with(workflow)).evaluate_agent_run(state)
        self.assertEqual(changes, {"evaluation_dir": "/tmp/seo_agent_runs/run-1/evaluation"})
        self.assertEqual(workflow.received["run_dir"], "/tmp/seo_agent_runs/run-1")
        self.assertEqual(workflow.received["reports_dir"], "/tmp/repo/seo_reports")
        self.assertEqual(workflow.received["pipeline_state"]["errors"], ["keywords: RuntimeError: no API key"])

    def test_a_broken_evaluation_is_recorded_and_never_raised(self):
        self.start_run_log()
        state = SeoPipelineState(github_url="https://github.com/o/r", reports_dir="/tmp/repo/seo_reports")
        workflow = RecordingEvaluationWorkflow(error=RuntimeError("judge exploded"))
        changes = SeoPipelineOrchestrator(self.factory_with(workflow)).evaluate_agent_run(state)
        self.assertEqual(changes, {"errors": ["evaluate: RuntimeError: judge exploded"]})

    def test_every_step_is_a_pipeline_step_span_and_an_optional_failure_marks_its_span(self):
        self.start_run_log()
        calls = []
        workflow = RecordingEvaluationWorkflow()
        state = orchestrator.run_pipeline("https://github.com/o/r", build=False, render=False,
                                          stage_workflow_factory=self.factory_with(workflow, calls))
        self.assertEqual(state.evaluation_dir, "/tmp/seo_agent_runs/run-1/evaluation")
        finished = {event.name: event for event in self.sink.events
                    if event.kind == SpanKind.PIPELINE_STEP and event.event_type == EVENT_FINISHED}
        self.assertEqual(list(finished), list(PIPELINE_STEP_NAMES))
        self.assertEqual(finished["keywords"].status, STATUS_ERROR)          # the fake keyword workflow raises
        self.assertEqual(finished["keywords"].error, "keywords: RuntimeError: no API key")
        self.assertTrue(finished["keywords"].attributes["optional"])
        self.assertEqual({name: event.status for name, event in finished.items() if name != "keywords"},
                         {name: STATUS_OK for name in PIPELINE_STEP_NAMES if name != "keywords"})
        step_errors = [event for event in self.sink.events if event.kind == PointKind.STEP_ERROR]
        self.assertEqual([event.name for event in step_errors], ["keywords"])
        # the evaluation saw the failure of step 4 in the pipeline state it was given
        self.assertEqual(workflow.received["pipeline_state"]["errors"], ["keywords: RuntimeError: no API key"])

    def test_a_required_step_that_raises_is_recorded_as_a_failed_span(self):
        self.start_run_log()

        class BrokenCloneFactory(FakeStageWorkflowFactory):
            def create_repository_cloner(self):
                raise RuntimeError("clone failed")

        with self.assertRaises(RuntimeError):
            orchestrator.run_pipeline("https://github.com/o/r", build=False, render=False,
                                      stage_workflow_factory=BrokenCloneFactory([]))
        finished = [event for event in self.sink.events
                    if event.kind == SpanKind.PIPELINE_STEP and event.event_type == EVENT_FINISHED]
        self.assertEqual([(event.name, event.status) for event in finished], [("clone", STATUS_ERROR)])
        self.assertEqual(finished[0].error, "RuntimeError: clone failed")


class InstallStepTests(unittest.TestCase):
    def test_skipped_without_build(self):
        state = SeoPipelineState(github_url="https://github.com/o/r", repo_path="/tmp/repo", build=False)
        with mock.patch("seo_agents.codebase_exploration.live_site_measurement.site_build_and_serve.site_builder_and_server.SiteBuilderAndServer.install") as install:
            self.assertEqual(SeoPipelineOrchestrator().install_dependencies(state), {})
        install.assert_not_called()

    def test_skipped_with_site_url(self):
        state = SeoPipelineState(github_url="https://github.com/o/r", repo_path="/tmp/repo", build=True,
                                 site_url="https://example.com")
        with mock.patch("seo_agents.codebase_exploration.live_site_measurement.site_build_and_serve.site_builder_and_server.SiteBuilderAndServer.install") as install:
            self.assertEqual(SeoPipelineOrchestrator().install_dependencies(state), {})
        install.assert_not_called()


class ReportBundleTests(unittest.TestCase):
    def test_collects_every_report_folder(self):
        with TemporaryDirectory() as tmp:
            reports = Path(tmp) / "seo_reports"
            for folder in ("site_model", "exploration", "keywords", "onpage", "offpage"):
                (reports / folder).mkdir(parents=True)
                (reports / folder / "index.json").write_text("{}")
            (reports / "repo_context.json").write_text("{}")
            files = report_bundle.report_files(tmp, site_model_dir=reports / "site_model",
                                               keywords_dir=reports / "keywords", onpage_dir=reports / "onpage",
                                               offpage_dir=reports / "offpage",
                                               repo_context_path=reports / "repo_context.json")
        self.assertEqual(sorted(files), ["seo_reports/exploration/index.json", "seo_reports/keywords/index.json",
                                         "seo_reports/offpage/index.json", "seo_reports/onpage/index.json",
                                         "seo_reports/repo_context.json",
                                         "seo_reports/site_model/index.json"])

    def test_report_file_that_is_not_text_is_listed_as_excluded_and_reported(self):
        with TemporaryDirectory() as tmp:
            repo = Path(tmp) / "my-site"
            offpage = repo / "seo_reports" / "offpage"
            offpage.mkdir(parents=True)
            (offpage / "summary.json").write_text("{}")
            (offpage / "ledger.json").write_bytes(b"\xff\xfe\x00 not utf-8")
            files = report_bundle.report_files(repo, offpage_dir=offpage)
            self.assertEqual(sorted(files), ["seo_reports/offpage/summary.json"])
            self.assertEqual(files.unreadable, {"seo_reports/offpage/ledger.json": 13})
            terminal = io.StringIO()
            with redirect_stdout(terminal):
                path = report_bundle.write_bundle("https://github.com/o/my-site", "c" * 40, repo, files,
                                                  bundle_dir=Path(tmp) / "out")
            bundle = json.loads(Path(path).read_text())
        self.assertEqual(sorted(bundle["files"]), ["seo_reports/offpage/summary.json"])
        self.assertEqual(bundle["excluded"], {"seo_reports/offpage/ledger.json": 13})
        self.assertIn("WARNING: not committing 1 report files that are not valid UTF-8 text: "
                      "seo_reports/offpage/ledger.json", terminal.getvalue())

    def test_write_bundle_scrubs_local_paths(self):
        with TemporaryDirectory() as tmp:
            repo = Path(tmp) / "my-site"
            repo.mkdir()
            files = {"seo_reports/repo_context.json": json.dumps({"root": str(repo)})}
            path = report_bundle.write_bundle("https://github.com/o/my-site", "b" * 40, repo, files,
                                              bundle_dir=Path(tmp) / "out")
            bundle = json.loads(Path(path).read_text())
        self.assertTrue(path.endswith("my-site-bbbbbbbbbbbb.json"))
        self.assertEqual(bundle["sha"], "b" * 40)
        self.assertNotIn(str(repo), json.dumps(bundle["files"]))


if __name__ == "__main__":
    unittest.main()
