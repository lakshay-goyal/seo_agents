"""CommandRunner: the interface every runner implements (run a shell command, write a file, close).

The clone, install and pull-request steps only talk to this interface, so the same code works whether the
commands go from the host into the Docker container (DockerContainerCommandRunner) or run directly inside the
container (LocalShellCommandRunner). CommandRunnerFactory picks the implementation.
"""

from abc import ABC, abstractmethod


class CommandRunner(ABC):
    """Run shell commands and write files in one place (the Docker container or the local shell)."""

    @abstractmethod
    def run(self, command, env=None):
        """Run `command` with bash; extra `env` variables are added for this command only. Returns a CommandResult."""

    @abstractmethod
    def write(self, path, content):
        """Write `content` (str or bytes) to `path`, creating parent folders."""

    def close(self):
        """Release whatever the runner holds (nothing by default)."""

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()
