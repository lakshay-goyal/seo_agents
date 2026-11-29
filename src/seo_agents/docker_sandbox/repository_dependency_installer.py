"""RepositoryDependencyInstaller: pipeline step 2, install the client repository's own dependencies.

Detects the framework from a repository snapshot, then lets the site server run the package manager it uses
(npm / pnpm / yarn / bun) as the unprivileged build user. The building blocks live in codebase_exploration
(they are reused there to build and serve the site); this class is the one place the pipeline reaches them.
"""


class RepositoryDependencyInstaller:
    """Tool: install a cloned repository's dependencies; returns (ok, install_log, limitations)."""

    def __init__(self, snapshot_tool=None, framework_detector=None, site_builder=None):
        """Each collaborator is injectable. None = the codebase_exploration default, imported only when install() runs
        (keeps importing docker_sandbox light)."""
        self.snapshot_tool = snapshot_tool
        self.framework_detector = framework_detector
        self.site_builder = site_builder

    def default_collaborators(self):
        """(snapshot tool, framework detector, site builder): the injected ones, else the codebase_exploration ones."""
        from seo_agents.codebase_exploration.live_site_measurement.site_build_and_serve.site_builder_and_server import SiteBuilderAndServer
        from seo_agents.codebase_exploration.source_code_analysis.repository_snapshot.framework_detection import FrameworkDetector
        from seo_agents.codebase_exploration.source_code_analysis.repository_snapshot.repository_snapshot import RepositorySnapshotTool

        return (self.snapshot_tool or RepositorySnapshotTool(), self.framework_detector or FrameworkDetector(),
                self.site_builder or SiteBuilderAndServer())

    def install(self, repo_path):
        snapshot_tool, framework_detector, site_builder = self.default_collaborators()
        snapshot = snapshot_tool.capture(repo_path)
        fingerprint = framework_detector.detect(snapshot)
        return site_builder.install(repo_path, fingerprint)
