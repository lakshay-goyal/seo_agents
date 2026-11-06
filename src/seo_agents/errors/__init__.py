"""Error layer shared by every package: exception types, CLI exit codes and the repeated error-handling helpers.

    errors/exceptions.py     ConfigurationError, InvalidInputError, PreconditionError, CommandFailedError
    errors/error_codes.py    CLI exit codes (EXIT_OK, EXIT_FAILURE, EXIT_INVALID_INPUT)
    errors/error_handler.py  describe_error / labelled_error formatting, log_failure, attempt (record and continue),
                             require_success (shell command results), exit_on_error (CLI boundary), reject_input,
                             close_quietly (best-effort cleanup)

Exceptions that belong to one adapter or stage stay next to it, because only that code raises or classifies them:
    infrastructure/llm/call_errors.py           ModelCallError, AuthError, TransportError (+ classify_error)
    infrastructure/seo_providers/http_cache.py  ProviderError
    infrastructure/typesafe/jev_client.py       JevError
    keyword_research/keyword_research.py        KeywordResearchConfigError (a ConfigurationError)
    repo_analysis/...                           ProfileError, XMLParseError, CrossReportReferenceError,
                                                ObservationValidationError

Like config/ and runtime/, this package never imports a feature package or infrastructure.
"""

from seo_agents.errors.error_codes import EXIT_FAILURE, EXIT_INVALID_INPUT, EXIT_OK
from seo_agents.errors.error_handler import (attempt, close_quietly, describe_error, exit_on_error, labelled_error,
                                             log_failure, reject_input, require_success)
from seo_agents.errors.exceptions import (CommandFailedError, ConfigurationError, InvalidInputError,
                                          PreconditionError)

__all__ = [
    "EXIT_OK", "EXIT_FAILURE", "EXIT_INVALID_INPUT",
    "CommandFailedError", "ConfigurationError", "InvalidInputError", "PreconditionError",
    "attempt", "close_quietly", "describe_error", "exit_on_error", "labelled_error", "log_failure", "reject_input",
    "require_success",
]
