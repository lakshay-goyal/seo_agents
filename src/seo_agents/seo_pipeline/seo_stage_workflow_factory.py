"""SeoStageWorkflowFactory: builds the one workflow / tool each pipeline step runs.

The orchestrator never constructs a stage class itself; it asks this factory (Dependency Inversion). Tests hand the
orchestrator a fake factory, and swapping a stage's implementation is a change in ONE method here.

    step 1 clone      create_repository_cloner(), create_command_runner()
    step 2 install    create_repository_dependency_installer()
    step 3 explore    create_codebase_exploration_workflow(...)
    step 4 keywords   create_keyword_research_workflow()
    step 5 onpage     create_seo_optimization_workflow()
    step 6 offpage    create_off_page_seo_workflow()
    step 7 bundle     create_report_bundle_writer()
    step 8 evaluate   create_agent_evaluation_workflow()

Imports are inside the methods so loading the pipeline does not import every stage up front.
"""


class SeoStageWorkflowFactory:
    """Create the collaborator of each pipeline step (one method per step)."""

    def create_repository_cloner(self):
        from seo_agents.docker_sandbox.git_repository_cloner import GitRepositoryCloner
        return GitRepositoryCloner()

    def create_command_runner(self):
        """The pipeline runs inside the container, so its commands run in the local shell."""
        from seo_agents.docker_sandbox.command_runners.command_runner_factory import CommandRunnerFactory
        return CommandRunnerFactory().create("local")

    def create_repository_dependency_installer(self):
        from seo_agents.docker_sandbox.repository_dependency_installer import RepositoryDependencyInstaller
        return RepositoryDependencyInstaller()

    def create_codebase_exploration_workflow(self, github_url, *, repo_path, site_url, build, render):
        from seo_agents.codebase_exploration.codebase_exploration_workflow import CodebaseExplorationWorkflow
        return CodebaseExplorationWorkflow(github_url, repo_path=repo_path, site_url=site_url, build=build,
                                           render=render)

    def create_keyword_research_workflow(self):
        from seo_agents.keyword_research.keyword_research_workflow import KeywordResearchWorkflow
        return KeywordResearchWorkflow()

    def create_seo_optimization_workflow(self):
        from seo_agents.seo_optimization.seo_optimization_workflow import SeoOptimizationWorkflow
        return SeoOptimizationWorkflow()

    def create_off_page_seo_workflow(self):
        from seo_agents.off_page_seo.off_page_seo_workflow import OffPageSeoWorkflow
        return OffPageSeoWorkflow()

    def create_report_bundle_writer(self):
        from seo_agents.report_publishing.report_bundle_writer import ReportBundleWriter
        return ReportBundleWriter()

    def create_agent_evaluation_workflow(self):
        from seo_agents.agent_evaluation.agent_evaluation_workflow import AgentEvaluationWorkflow
        return AgentEvaluationWorkflow()
