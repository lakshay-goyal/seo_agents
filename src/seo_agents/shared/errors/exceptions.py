"""Exception types shared across packages.

Each one subclasses the built-in exception the code raised before it existed (ValueError or RuntimeError), so
existing `except ValueError` / `except RuntimeError` handlers and messages keep working unchanged.
"""


class ConfigurationError(RuntimeError):
    """A required setting is missing (e.g. GITHUB_TOKEN, OPENROUTER_API_KEY): the operation cannot start."""


class InvalidInputError(ValueError):
    """A caller-supplied value (URL, CLI argument, path, branch name, commit SHA, env entry) failed verification."""


class PreconditionError(RuntimeError):
    """The inputs are valid but the state is not safe to continue (nothing to publish, protected branch, ...)."""


class CommandFailedError(RuntimeError):
    """A shell command (Docker, git, gh, pip) exited non-zero. `result` is its CommandResult, when there is one."""

    def __init__(self, message, result=None):
        super().__init__(message)
        self.result = result
