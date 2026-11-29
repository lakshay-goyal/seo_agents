"""SEO pipeline orchestrator: the whole analysis run, one step after another. Read this file top to bottom.

Runs INSIDE the sandbox container (started by docker_sandbox/container_phase_entrypoint.py, `analyze` phase, no
GitHub token). The PR is opened afterwards by the separate `publish` phase, which only reads the bundle written by
step 7.

    START
      -> clone        1. clone the GitHub repository into the sandbox
      -> install      2. install the repository's own dependencies (only with --build and no --site-url)
      -> explore      3. explore the repository -> seo_reports/*.json (incl. Lighthouse / Web Vitals measurements)
      -> keywords     4. keyword research for every page; the Jev judge accepts or rejects each keyword
      -> onpage       5. on-page content + technical SEO change proposals (performance, security, crawlability, ...)
      -> offpage      6. off-page SEO: link opportunities, credibility + spam risk, approval-gated outreach drafts,
                         live checks of reported links, measurement (nothing is sent or submitted)
      -> bundle       7. collect every report into one bundle JSON for the publish phase
      -> evaluate     8. evaluate THIS run: read the run log and the reports, run every evaluator (plain-code checks
                         and LLM judges), write <run folder>/evaluation/ and send the scores to Langfuse
    END

Every step is one method of SeoPipelineOrchestrator: it receives the SeoPipelineState, calls ONE workflow or tool
(created by SeoStageWorkflowFactory, passed in through the constructor), and returns only the fields it changed.
Steps 1-3 and 7 must succeed (an exception stops the run). Steps 4-6 and 8 are allowed to fail: the error is
recorded in `errors` and the exploration reports are still published.

Every step runs inside a `pipeline_step` span of the agent run log (shared/observability/agent_run_logger.py), so the
log shows when each step started, how long it took and whether it failed; see logged_pipeline_step() at the bottom.

Why the evaluation is the last step, after the bundle: the bundle is what goes into the client's pull request, and
the evaluation is about the AGENT (how well this run went), not about the client's site. Running it after step 7
keeps the evaluation report out of the PR and lets the evaluators see every earlier step finished.

Why on-page and technical SEO are one step: both are checks of the same SeoOptimizationWorkflow, whose final QA
check removes duplicates across ALL checks and writes one seo_reports/onpage/ folder. Keyword research runs first
because the on-page `keyword_plan` check reads seo_reports/keywords/keyword_map.json.

Why off-page is its own step after on-page: it works on OTHER people's websites (prospects, publishers, live links),
not on the client's pages, so it shares no checks with step 5. It reads the keyword business profile (brand, topics)
from step 4 and the site pages from step 3, and keeps its own ledger in seo_reports/offpage/ledger.json.
"""

from dataclasses import asdict
from pathlib import Path

from langgraph.graph import END, START, StateGraph

from seo_agents.seo_pipeline.seo_pipeline_state import SeoPipelineState
from seo_agents.seo_pipeline.seo_stage_workflow_factory import SeoStageWorkflowFactory
from seo_agents.shared.errors.error_reporting import log_failure
from seo_agents.shared.observability.agent_run_event import OPTIONAL_PIPELINE_STEPS, PointKind, SpanKind
from seo_agents.shared.observability.agent_run_logger import get_agent_run_logger
from seo_agents.shared.workflow_support.step_logger import done, log, start
from seo_agents.utils.config import setting_text


class SeoPipelineOrchestrator:
    """The eight pipeline steps as methods, wired into one straight LangGraph line by build_graph()."""

    def __init__(self, stage_workflow_factory=None):
        self.stage_workflow_factory = stage_workflow_factory or SeoStageWorkflowFactory()

    # ------------------------------------------------------------ steps
    def clone_repository(self, state):
        """Step 1: fresh clone of the repository; remember the analysed commit."""
        cloner = self.stage_workflow_factory.create_repository_cloner()
        runner = self.stage_workflow_factory.create_command_runner()
        repo_path = cloner.clone(runner, state.github_url)
        commit_sha = cloner.head_sha(runner, repo_path)
        log("analysed commit: " + str(commit_sha))
        return {"repo_path": repo_path, "commit_sha": commit_sha}

    def install_dependencies(self, state):
        """Step 2: install the repository's dependencies (npm/pnpm/yarn/bun) as the unprivileged build user.

        Only needed when step 3 builds the site itself. A failed install does not stop the run: step 3 then
        analyses the source only and records why.
        """
        if state.site_url:
            log("skipped: measuring the deployed site " + state.site_url + ", nothing to install")
            return {}
        if not state.build:
            log("skipped: building is off (pass --build to install and build the repository)")
            return {}

        installer = self.stage_workflow_factory.create_repository_dependency_installer()
        ok, install_log, limitations = installer.install(state.repo_path)
        for line in install_log + limitations:
            log("install: " + line)
        log("dependencies installed" if ok else "dependency install failed; exploration will be source-only")
        return {}

    def explore_repository(self, state):
        """Step 3: run every exploration collector and the site model; writes JSON files under <repo>/seo_reports/."""
        workflow = self.stage_workflow_factory.create_codebase_exploration_workflow(
            state.github_url, repo_path=state.repo_path, site_url=state.site_url, build=state.build,
            render=state.render)
        result = workflow.run()
        site_model_dir = result.get("site_model_dir")
        reports_dir = Path(site_model_dir).parent if site_model_dir else Path(state.repo_path) / "seo_reports"
        return {"reports_dir": str(reports_dir),
                "site_model_dir": site_model_dir,
                "repo_context_path": result.get("repo_context_path"),
                "legacy_reports": result.get("artifacts") or {}}

    def research_keywords(self, state):
        """Step 4: generate, measure and judge (Jev) keywords for every page -> seo_reports/keywords/."""
        try:
            result = self.stage_workflow_factory.create_keyword_research_workflow().run(state.reports_dir)
        except Exception as error:  # noqa: BLE001 - optional step: the exploration PR still opens
            return {"errors": state.errors + [log_failure("keywords", error, limit=300)]}
        keywords_dir = (result.get("written") or {}).get("out_dir") or result.get("out_dir")
        return {"keywords_dir": keywords_dir}

    def propose_onpage_and_technical_seo_changes(self, state):
        """Step 5: on-page content and technical SEO checks for every page -> change proposals in seo_reports/onpage/.

        Nothing in the repository is edited; the proposals are reviewed in the PR."""
        try:
            workflow = self.stage_workflow_factory.create_seo_optimization_workflow()
            result = workflow.run(state.reports_dir, site_url=state.site_url)
        except Exception as error:  # noqa: BLE001 - optional step: the exploration PR still opens
            return {"errors": state.errors + [log_failure("onpage", error, limit=300)]}
        return {"onpage_dir": result.get("out_dir")}

    def find_and_track_off_page_opportunities(self, state):
        """Step 6: off-page SEO -> seo_reports/offpage/ (opportunities, evidence, drafts awaiting approval, ledger).

        Nothing is sent, submitted or posted; a person approves and sends outreach with the off_page_seo CLI."""
        try:
            workflow = self.stage_workflow_factory.create_off_page_seo_workflow()
            result = workflow.run(state.reports_dir, site_url=state.site_url)
        except Exception as error:  # noqa: BLE001 - optional step: the exploration PR still opens
            return {"errors": state.errors + [log_failure("offpage", error, limit=300)]}
        return {"offpage_dir": result.get("out_dir")}

    def write_report_bundle(self, state):
        """Step 7: collect every report file into one bundle JSON that the publish phase turns into a PR."""
        bundle_writer = self.stage_workflow_factory.create_report_bundle_writer()
        files = bundle_writer.report_files(state.repo_path, site_model_dir=state.site_model_dir,
                                           keywords_dir=state.keywords_dir, onpage_dir=state.onpage_dir,
                                           offpage_dir=state.offpage_dir, repo_context_path=state.repo_context_path)
        bundle_path = bundle_writer.write_bundle(state.github_url, state.commit_sha, state.repo_path, files,
                                                 state.legacy_reports)
        return {"bundle_path": bundle_path}

    def evaluate_agent_run(self, state):
        """Step 8: evaluate this run -> <run folder>/evaluation/evaluation_report.{json,md} (+ scores in Langfuse).

        The evaluators read two things: the run log written so far (every step, node, tool call and model call) and
        the reports of steps 3-6. Nothing here changes the reports or the bundle. Without a run log
        (SEO_OBSERVABILITY=0) there is nothing to evaluate, so the step is skipped."""
        run_dir = get_agent_run_logger().run_dir
        if run_dir is None:
            log("skipped: the run log is off (SEO_OBSERVABILITY=0), so there is nothing to evaluate")
            return {}
        try:
            workflow = self.stage_workflow_factory.create_agent_evaluation_workflow()
            result = workflow.run(run_dir, reports_dir=state.reports_dir, pipeline_state=asdict(state))
        except Exception as error:  # noqa: BLE001 - optional step: a broken evaluation never fails the run
            return {"errors": state.errors + [log_failure("evaluate", error, limit=300)]}
        return {"evaluation_dir": result.get("out_dir")}

    # ------------------------------------------------------------ graph: one straight line
    def build_graph(self):
        graph = StateGraph(SeoPipelineState)

        graph.add_node("clone", logged_pipeline_step("clone", "1/8 clone", self.clone_repository))
        graph.add_node("install", logged_pipeline_step("install", "2/8 install dependencies", self.install_dependencies))
        graph.add_node("explore", logged_pipeline_step("explore", "3/8 explore repository", self.explore_repository))
        graph.add_node("keywords", logged_pipeline_step("keywords", "4/8 keyword research", self.research_keywords))
        graph.add_node("onpage", logged_pipeline_step("onpage", "5/8 on-page + technical SEO",
                                                      self.propose_onpage_and_technical_seo_changes))
        graph.add_node("offpage", logged_pipeline_step("offpage", "6/8 off-page SEO",
                                                       self.find_and_track_off_page_opportunities))
        graph.add_node("bundle", logged_pipeline_step("bundle", "7/8 write bundle", self.write_report_bundle))
        graph.add_node("evaluate", logged_pipeline_step("evaluate", "8/8 evaluate run", self.evaluate_agent_run))

        graph.add_edge(START, "clone")
        graph.add_edge("clone", "install")
        graph.add_edge("install", "explore")
        graph.add_edge("explore", "keywords")
        graph.add_edge("keywords", "onpage")
        graph.add_edge("onpage", "offpage")
        graph.add_edge("offpage", "bundle")
        graph.add_edge("bundle", "evaluate")
        graph.add_edge("evaluate", END)

        return graph.compile()

    def run(self, github_url, site_url=None, *, build=False, render=False):
        """Run steps 1-8 and return the final SeoPipelineState (its `bundle_path` goes to the publish phase)."""
        first = SeoPipelineState(github_url=github_url, site_url=site_url, build=build, render=render)
        final = self.build_graph().invoke(first)
        state = SeoPipelineState(**final)
        for error in state.errors:
            log("step failed (run continued): " + error)
        return state


def run_pipeline(github_url, site_url=None, *, build=None, render=None, stage_workflow_factory=None):
    """Entry point used by the container's `analyze` phase. build / render default to SEO_BUILD / SEO_RENDER."""
    if build is None:
        build = strict_env_flag("SEO_BUILD")
    if render is None:
        render = strict_env_flag("SEO_RENDER")
    orchestrator = SeoPipelineOrchestrator(stage_workflow_factory)
    return orchestrator.run(github_url, site_url, build=build, render=render)


# ---------------------------------------------------------------- small helpers
def logged_pipeline_step(step_name, label, step):
    """Wrap a step so the run log shows when it starts, how long it took and whether it failed.

    Two things are written for every step:
      - the terminal lines 'START step 4/8 keyword research' / 'DONE step ... (12.3s)' (as before);
      - a `pipeline_step` span named `step_name` in the agent run log. Everything logged while the step runs
        (workflow nodes, tool calls, model calls) is recorded as happening inside it.

    An optional step (4, 5, 6, 8) catches its own exception and returns it in `errors`. The span is then marked
    failed and a `step_error` point is logged, so the evaluators see the failure although no exception escaped.
    An exception of a required step escapes: the span records it and the run stops."""
    def run(state):
        logger = get_agent_run_logger()
        attributes = {"label": label, "optional": step_name in OPTIONAL_PIPELINE_STEPS}
        with logger.span(SpanKind.PIPELINE_STEP, step_name, attributes=attributes) as span:
            begun = start("step " + label)
            changes = step(state)
            done("step " + label, begun)
            new_errors = (changes.get("errors") or [])[len(state.errors):]
            for error in new_errors:
                span.mark_error(error)
                logger.point(PointKind.STEP_ERROR, step_name, message=error, attributes={"error": error})
            span.set_output(sorted(changes))
        return changes
    run.__name__ = step.__name__
    return run


def strict_env_flag(name):
    """Strict on/off reader of a setting (utils/config.py): True only for '1', 'true' or 'yes' (any case).

    Not the same rule as utils.config.setting_flag_where_empty_means_off; kept separate on purpose."""
    return (setting_text(name) or "").lower() in {"1", "true", "yes"}
