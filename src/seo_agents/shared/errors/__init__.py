"""Error layer shared by every package: exception types, CLI exit codes and the repeated error-handling helpers.

Files, in reading order:
    exceptions.py       ConfigurationError, InvalidInputError, PreconditionError, CommandFailedError
    exit_codes.py       CLI exit codes (EXIT_OK, EXIT_FAILURE, EXIT_INVALID_INPUT)
    error_reporting.py  describe_error / labelled_error formatting, log_failure, attempt (record and continue),
                        require_success (shell command results), exit_on_error (CLI boundary), reject_input,
                        close_quietly (best-effort cleanup)

Exceptions that belong to one adapter or stage stay next to it, because only that code raises or classifies them:
    external_service_clients/openrouter_llm/model_call_retry.py         ModelCallError, AuthError, TransportError
                                                                         (+ classify_error)
    external_service_clients/keyword_data_apis/cached_http_transport.py  ProviderError
    external_service_clients/typesafe_jev/jev_decision_model_client.py   JevError
    keyword_research/keyword_research_settings.py                        KeywordResearchConfigError (a ConfigurationError)
    codebase_exploration/...                                             ProfileError, XMLParseError,
                                                                         CrossReportReferenceError,
                                                                         ObservationValidationError

Like shared/config/ and shared/workflow_support/, this package never imports a feature package or
external_service_clients.
"""

from seo_agents.shared.errors.exit_codes import EXIT_FAILURE, EXIT_INVALID_INPUT, EXIT_OK
from seo_agents.shared.errors.error_reporting import (attempt, close_quietly, describe_error, exit_on_error, labelled_error,
                                             log_failure, reject_input, require_success)
from seo_agents.shared.errors.exceptions import (CommandFailedError, ConfigurationError, InvalidInputError,
                                          PreconditionError)

__all__ = [
    "EXIT_OK", "EXIT_FAILURE", "EXIT_INVALID_INPUT",
    "CommandFailedError", "ConfigurationError", "InvalidInputError", "PreconditionError",
    "attempt", "close_quietly", "describe_error", "exit_on_error", "labelled_error", "log_failure", "reject_input",
    "require_success",
]
