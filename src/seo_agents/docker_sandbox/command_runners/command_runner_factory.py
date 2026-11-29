"""CommandRunnerFactory: create the CommandRunner for a key ('docker' on the host, 'local' inside the container).

    COMMAND_RUNNER_KEYS  the keys you can ask for, in the order a run uses them
    create(key)          'docker' -> DockerContainerCommandRunner (boots a fresh container, or reuses the named one
                                     when SEO_SANDBOX_REUSE=1)
                         'local'  -> LocalShellCommandRunner (commands run directly with bash)

Add a new runner by writing a CommandRunner subclass and one `create_<key>_runner` method + one line in `create`.
"""

import uuid

from seo_agents.docker_sandbox.command_runners.docker_container_command_runner import (REUSABLE_CONTAINER_NAME,
                                                                                         start_docker_container)
from seo_agents.docker_sandbox.command_runners.local_shell_command_runner import LocalShellCommandRunner
from seo_agents.utils.config import setting_text

COMMAND_RUNNER_KEYS = ("docker", "local")


class CommandRunnerFactory:
    """Create a CommandRunner by key; the one place that decides how the Docker container is named and reused."""

    def create(self, key):
        runner_builders = {
            "docker": self.create_docker_runner,
            "local": self.create_local_runner,
        }
        if key not in runner_builders:
            raise ValueError("unknown command runner " + repr(key) + "; expected one of " + ", ".join(COMMAND_RUNNER_KEYS))
        return runner_builders[key]()

    def create_docker_runner(self):
        """A runner for a fresh per-run container (removed by close()), or the named reusable one with SEO_SANDBOX_REUSE=1."""
        reuse = setting_text("SEO_SANDBOX_REUSE") == "1"
        name = REUSABLE_CONTAINER_NAME if reuse else "seo-agents-" + uuid.uuid4().hex[:12]
        return start_docker_container(name, reuse=reuse)

    def create_local_runner(self):
        """A runner that executes commands directly (used inside the container)."""
        return LocalShellCommandRunner()
