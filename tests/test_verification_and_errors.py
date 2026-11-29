"""Verification layer (verification/) and error layer (errors/): messages, exception types and CLI exit codes."""

import os
import re
from types import SimpleNamespace
from unittest import mock

import pytest

from seo_agents import main as cli
from seo_agents.shared.errors import (EXIT_INVALID_INPUT, CommandFailedError, ConfigurationError, InvalidInputError,
                               PreconditionError, attempt, describe_error, exit_on_error, labelled_error, log_failure,
                               reject_input, require_success)
from seo_agents.keyword_research.keyword_research_workflow import KeywordResearchConfigError
from seo_agents.docker_sandbox import container_phase_entrypoint
from seo_agents.docker_sandbox.container_phase_entrypoint import ContainerRequest
from seo_agents.shared.precondition_verifiers import EnvironmentVerifier, GitHubVerifier, InputVerifier


# ---------------------------------------------------------------- errors/
def test_describe_and_label_errors():
    error = ValueError('x' * 10)
    assert describe_error(error) == 'ValueError: ' + 'x' * 10
    assert describe_error(error, 3) == 'ValueError: xxx'
    assert labelled_error('keywords', error, 3) == 'keywords: ValueError: xxx'


def test_log_failure_logs_and_returns_the_message(capsys):
    assert log_failure('onpage', RuntimeError('boom')) == 'onpage: RuntimeError: boom'
    assert 'onpage: RuntimeError: boom' in capsys.readouterr().out


def test_attempt_records_and_returns_default():
    errors = []
    assert attempt(lambda: 1 / 0, 'expand', errors, default='d') == 'd'
    assert errors == ['expand: ZeroDivisionError: division by zero']
    assert attempt(lambda: 5, 'expand', errors) == 5 and len(errors) == 1


def test_require_success():
    ok = SimpleNamespace(success=True)
    assert require_success(ok, 'unused') is ok
    failed = SimpleNamespace(success=False, stdout='out', stderr='err')
    with pytest.raises(CommandFailedError) as raised:
        require_success(failed, 'Clone failed:\n', include_output=True)
    assert str(raised.value) == 'Clone failed:\nouterr'
    assert raised.value.result is failed and isinstance(raised.value, RuntimeError)
    with pytest.raises(CommandFailedError, match='^no output$'):
        require_success(failed, 'no output')


def test_exit_on_error_only_converts_the_given_types():
    with pytest.raises(SystemExit) as raised, exit_on_error(ConfigurationError):
        raise ConfigurationError('missing key')
    assert raised.value.code == 'missing key'
    with pytest.raises(ValueError), exit_on_error(ConfigurationError):
        raise ValueError('not converted')


def test_reject_input_logs_and_returns_exit_code(capsys):
    assert reject_input('bad url') == EXIT_INVALID_INPUT == 2
    assert 'error: bad url' in capsys.readouterr().out


def test_exception_types_keep_their_builtin_bases():
    assert issubclass(InvalidInputError, ValueError)
    assert all(issubclass(e, RuntimeError) for e in (ConfigurationError, PreconditionError, CommandFailedError))
    assert issubclass(KeywordResearchConfigError, ConfigurationError)


# ---------------------------------------------------------------- verification/
def test_github_verifier_messages():
    verifier = GitHubVerifier()
    assert verifier.verify_repository_url('https://github.com/a/b') == 'https://github.com/a/b'
    with pytest.raises(InvalidInputError, match=r"^Not a valid GitHub repository URL: 'x'$"):
        verifier.verify_repository_url('x')
    with pytest.raises(InvalidInputError, match=r"^Refusing to clone a non-GitHub or malformed URL: 'x'$"):
        verifier.verify_repository_url('x', 'Refusing to clone a non-GitHub or malformed URL')
    verifier.verify_base_sha(None)
    verifier.verify_base_sha('a' * 40)
    with pytest.raises(InvalidInputError, match='base_sha must be a full commit SHA'):
        verifier.verify_base_sha('abc')
    for branch in ('a..b', 'a b', ''):
        with pytest.raises(InvalidInputError, match='Unsafe branch name'):
            verifier.verify_branch(branch)
    with pytest.raises(PreconditionError, match='Unexpected GitHub login'):
        verifier.verify_login('bad login!')
    for branch in ('main', 'master', 'HEAD'):
        with pytest.raises(PreconditionError, match='refusing to push on ' + branch):
            verifier.verify_push_branch(branch)
    verifier.verify_push_branch('seo-agents/x')


def test_environment_verifier():
    verifier = EnvironmentVerifier()
    with mock.patch.dict(os.environ, {'GITHUB_TOKEN': ''}):
        with pytest.raises(ConfigurationError, match='Set GITHUB_TOKEN in .env first'):
            verifier.github_token()
    with mock.patch.dict(os.environ, {'GITHUB_TOKEN': 't'}):
        assert verifier.github_token() == 't'
    with mock.patch.dict(os.environ, {}, clear=True), pytest.raises(KeywordResearchConfigError, match='no key'):
        verifier.require('OPENROUTER_API_KEY', 'no key', error=KeywordResearchConfigError)
    verifier.verify_env_file_entries({'A': 'x', 'B': None})
    for env in ({'A': 'x\ny'}, {'A': 'x\ry'}, {'A=B': 'x'}, {'': 'x'}):
        with pytest.raises(InvalidInputError, match='cannot be passed through --env-file'):
            verifier.verify_env_file_entries(env)


@pytest.mark.parametrize('argv, message', [
    ([], 'usage: container_phase_entrypoint.py'),
    (['publish'], 'usage: container_phase_entrypoint.py'),
    (['analyze', 'https://github.com/a/b;rm'], "Refusing malformed GitHub URL: 'https://github.com/a/b;rm'"),
    (['', 'x'], "Refusing malformed GitHub URL: ''"),
])
def test_container_request_verification(argv, message):
    with pytest.raises(InvalidInputError, match='^' + re.escape(message)):
        InputVerifier().verify_container_request(ContainerRequest.from_argv(argv))


def test_publish_needs_a_bundle_path():
    request = ContainerRequest.from_argv(['publish', 'https://github.com/a/b'])
    InputVerifier().verify_container_request(request)
    with pytest.raises(InvalidInputError, match='publish needs the bundle path printed by analyze'):
        InputVerifier().verify_bundle_argument(request)


def test_input_verifier_bundle_and_paths():
    verifier = InputVerifier()
    verifier.verify_bundle({'github_url': 'https://github.com/a/b'}, 'https://github.com/a/b')
    with pytest.raises(InvalidInputError, match='Bundle was produced for a different repository'):
        verifier.verify_bundle({'github_url': 'https://github.com/x/y'}, 'https://github.com/a/b')
    assert verifier.verify_relative_path('seo_reports/a.json') == 'seo_reports/a.json'
    for bad in ('', '/abs', 'a/../b', 'a\0b'):
        with pytest.raises(InvalidInputError, match='must stay inside the repository'):
            verifier.verify_relative_path(bad)


# ---------------------------------------------------------------- CLI boundaries
def test_seo_agents_cli_exit_codes():
    with mock.patch.object(cli.CommandRunnerFactory, 'create') as create:
        assert cli.main(['https://gitlab.com/a/b']) == 2
        with mock.patch.dict(os.environ, {'GITHUB_TOKEN': ''}), pytest.raises(ConfigurationError):
            cli.main(['https://github.com/a/b'])
    create.assert_not_called()


def test_seo_agents_cli_closes_the_sandbox_on_failure():
    sandbox = mock.Mock()
    with mock.patch.dict(os.environ, {'GITHUB_TOKEN': 't'}), mock.patch.object(cli.CommandRunnerFactory, 'create', return_value=sandbox), \
            mock.patch.object(cli.HostSideSandboxRunner, 'run', side_effect=RuntimeError('boom')), pytest.raises(RuntimeError):
        cli.main(['https://github.com/a/b'])
    sandbox.close.assert_called_once()


def test_container_phase_entrypoint_exits_with_the_verifier_message():
    with pytest.raises(SystemExit) as raised:
        container_phase_entrypoint.main(['analyze', 'not-a-url'])
    assert raised.value.code == "Refusing malformed GitHub URL: 'not-a-url'"


def test_environment_verifier_settings_and_credentials():
    verifier = EnvironmentVerifier()
    assert verifier.positive_int('OPENROUTER_MAX_TOKENS', 7) == 7
    with mock.patch.dict(os.environ, {}, clear=True):
        assert verifier.positive_int('OPENROUTER_MAX_TOKENS') == 32768     # the value in utils/config.py
    with mock.patch.dict(os.environ, {'OPENROUTER_MAX_TOKENS': '10'}):
        assert verifier.positive_int('OPENROUTER_MAX_TOKENS') == 10
    for value in ('', 'abc', '0', '-1'):
        with mock.patch.dict(os.environ, {'OPENROUTER_MAX_TOKENS': value}), \
                pytest.raises(ValueError, match='^OPENROUTER_MAX_TOKENS must be a positive integer$'):
            verifier.positive_int('OPENROUTER_MAX_TOKENS')
    verifier.require_credentials(True, 'gsc', RuntimeError)
    with pytest.raises(RuntimeError, match='^gsc: credentials not configured$'):
        verifier.require_credentials(False, 'gsc', RuntimeError)


def test_site_model_dir_must_hold_an_index(tmp_path):
    with pytest.raises(FileNotFoundError, match='No site model index.json under'):
        InputVerifier().verify_site_model_dir(tmp_path, tmp_path)
    (tmp_path / 'index.json').write_text('{}')
    InputVerifier().verify_site_model_dir(tmp_path, tmp_path)


def test_environment_verifier_bounds_flags_and_model_policy():
    verifier = EnvironmentVerifier()
    assert verifier.bounded_int('SEO_REPAIR_ROUNDS', 3, 0, 50) == 3
    with mock.patch.dict(os.environ, {}, clear=True):
        assert verifier.bounded_int('SEO_REPAIR_ROUNDS', None, 0, 50) == 4      # the value in utils/config.py
    with pytest.raises(ValueError, match='^SEO_REPAIR_ROUNDS must be an integer from 0 to 50$'):
        verifier.bounded_int('SEO_REPAIR_ROUNDS', 51, 0, 50)
    with mock.patch.dict(os.environ, {'SEO_NO_LLM': '1'}), pytest.raises(RuntimeError, match='needs a model'):
        verifier.forbid_flag('SEO_NO_LLM', 'needs a model', error=RuntimeError)
    with mock.patch.dict(os.environ, {'SEO_ALLOW_LARGE': ''}):
        with pytest.raises(ValueError, match='offline-only'):
            verifier.verify_model_tier('large')
        verifier.verify_model_tier('large', allow_large=True)
        verifier.verify_model_tier('mid')
    with pytest.raises(ValueError, match='^Invalid OPENROUTER_REASONING_EFFORT$'):
        verifier.verify_reasoning_effort('ultra', {'low', 'high'})


def test_input_verifier_choices_snapshot_and_reports():
    verifier = InputVerifier()
    with pytest.raises(ValueError, match='^Unknown exploration category: x$'):
        verifier.verify_choice('x', {'metadata'}, 'Unknown exploration category: x', error=ValueError)
    with pytest.raises(ValueError, match='No captured textual source'):
        verifier.verify_source_captured({'files': []})
    with pytest.raises(InvalidInputError, match='in-memory reports dictionary'):
        verifier.verify_reports([], {'metadata'})
    with pytest.raises(InvalidInputError, match=re.escape("Unknown report categories: ['zzz']")):
        verifier.verify_reports({'zzz': {}}, {'metadata'})
    with pytest.raises(PreconditionError, match='Nothing to publish'):
        verifier.verify_reports({}, {'metadata'})
    verifier.verify_reports({}, {'metadata'}, require_any=False)


def test_close_quietly_drops_cleanup_failures_only():
    from seo_agents.shared.errors import close_quietly
    calls = []
    close_quietly(lambda: calls.append('closed'))
    close_quietly(None)
    close_quietly(mock.Mock(side_effect=RuntimeError('already closed')))
    assert calls == ['closed']
    with pytest.raises(KeyboardInterrupt):
        close_quietly(mock.Mock(side_effect=KeyboardInterrupt))


def test_spend_cap_hint_and_narrow_close():
    verifier = EnvironmentVerifier()
    verifier.verify_spend_cap(0.5, None, 'dataforseo', RuntimeError)
    verifier.verify_spend_cap(0.5, 1.0, 'dataforseo', RuntimeError)
    with pytest.raises(RuntimeError, match=re.escape('dataforseo: SEO_KEYWORD_MAX_SPEND reached (1.2346 USD)')):
        verifier.verify_spend_cap(1.23456, 1.0, 'dataforseo', RuntimeError)
    failed = SimpleNamespace(success=False, stdout='o', stderr='e')
    with pytest.raises(CommandFailedError, match='^Tool install failed\noe\nretry by hand$'):
        require_success(failed, 'Tool install failed\n', include_output=True, hint='\nretry by hand')
    from seo_agents.shared.errors import close_quietly
    close_quietly(mock.Mock(side_effect=OSError('gone')), ignore=OSError)
    with pytest.raises(ValueError):
        close_quietly(mock.Mock(side_effect=ValueError('not ignored')), ignore=OSError)
