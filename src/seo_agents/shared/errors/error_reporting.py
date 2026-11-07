"""Repeated error handling, in one place.

    describe_error(error, limit)          'ValueError: message'           (message cut to `limit` characters)
    labelled_error(label, error, limit)   'keywords: ValueError: message'
    log_failure(label, error, limit)      labelled_error(...), also written to the run log
    attempt(fn, label, errors, default)   fn(), or `default` after recording the failure in `errors` (never fatal)
    require_success(result, message)      a shell command's result, or CommandFailedError(message [+ output + hint])
    exit_on_error(*types)                 CLI boundary: those exceptions become SystemExit(message) (exit code 1)
    reject_input(message)                 CLI boundary: log 'error: <message>' and return EXIT_INVALID_INPUT
    close_quietly(close, ignore)          best-effort cleanup in a finally block (browser, context, HTTP error body,
                                          temp file)

`attempt` records every failure and the rest raise or log, except `close_quietly`: it is the one deliberate,
documented place where a cleanup failure is dropped, so it can never mask the result being returned or raised.
"""

from contextlib import contextmanager

from seo_agents.shared.errors.exit_codes import EXIT_INVALID_INPUT
from seo_agents.shared.errors.exceptions import CommandFailedError
from seo_agents.shared.workflow_support.step_logger import log


def describe_error(error, limit=None):
    """'<ExceptionType>: <message>'; the message is cut to `limit` characters when a limit is given."""
    message = str(error)
    return type(error).__name__ + ': ' + (message if limit is None else message[:limit])


def labelled_error(label, error, limit=None):
    """'<label>: <ExceptionType>: <message>'."""
    return label + ': ' + describe_error(error, limit)


def log_failure(label, error, limit=None):
    """labelled_error(...) written to the run log; returns the same text so callers can record it."""
    message = labelled_error(label, error, limit)
    log(message)
    return message


def attempt(fn, label, errors, default=(), limit=200):
    """fn(), or `default` after recording '<label>: <Type>: <message[:limit]>' in errors (provider failure, never fatal)."""
    try:
        return fn()
    except Exception as error:  # noqa: BLE001 - a provider failure is recorded, never fatal
        errors.append(labelled_error(label, error, limit))
        return default


def command_output(result):
    """stdout followed by stderr of a CommandResult."""
    return result.stdout + result.stderr


def require_success(result, message, *, include_output=False, hint=''):
    """`result` when its command exited 0; otherwise CommandFailedError(message), followed by the command's
    stdout + stderr when include_output is set, then `hint` (all built only on failure)."""
    if not result.success:
        raise CommandFailedError(message + (command_output(result) if include_output else '') + hint, result)
    return result


@contextmanager
def exit_on_error(*error_types):
    """Turn the given exceptions into SystemExit(str(error)): the message goes to stderr, the exit code is 1."""
    try:
        yield
    except error_types as error:
        raise SystemExit(str(error))


def reject_input(message):
    """Log 'error: <message>' and return the exit code for invalid CLI input."""
    log("error: " + message)
    return EXIT_INVALID_INPUT


def close_quietly(close, ignore=Exception):
    """Call `close()` (skipped when None) and drop a failure of type `ignore`: shutting a resource down is best
    effort and must not replace the result or exception the caller is returning."""
    if close is None:
        return
    try:
        close()
    except ignore:  # cleanup is best effort by design
        pass
