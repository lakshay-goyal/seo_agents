"""CommandResult: the stdout, stderr and exit code of one shell command (from any CommandRunner)."""


class CommandResult:
    """Outcome of one command (run locally or inside the Docker container)."""

    def __init__(self, stdout, stderr, exit_code):
        self.stdout = stdout
        self.stderr = stderr
        self.exit_code = exit_code

    @property
    def success(self):
        return self.exit_code == 0
