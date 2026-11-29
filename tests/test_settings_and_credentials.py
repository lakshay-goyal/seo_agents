"""utils/config.py (settings with their values, overridable by an environment variable of the same name) and
utils/env_config.py (credentials read from the environment at call time)."""

import inspect
import os
from pathlib import Path
from unittest import mock

import pytest

from seo_agents import main
from seo_agents.utils import config, env_config
from seo_agents.utils.config import (setting_default, setting_float, setting_flag, setting_flag_where_empty_means_off,
                                     setting_int, setting_is_overridden, setting_text)

REPO_ROOT = Path(__file__).parents[1]
ACCESSORS = {name: function for name, function in inspect.getmembers(env_config, inspect.isfunction)
             if function.__module__ == env_config.__name__
             and name not in {'credential_value', 'load_env_files', 'drop_blank_env'}}


# ---------------------------------------------------------------- utils/config.py readers
def test_setting_text_uses_the_override_else_the_configured_value():
    with mock.patch.dict(os.environ, {}, clear=True):
        assert setting_text('SEO_MAX_PAGES') == str(config.SEO_MAX_PAGES)
        assert setting_text('SEO_SITE_URL') is None                     # None = not set
        assert setting_text('SEO_RENDER') == '0' and setting_text('SEO_GAP_WORKERS') == '1'   # booleans read as 0 / 1
        assert not setting_is_overridden('SEO_MAX_PAGES')
    with mock.patch.dict(os.environ, {'SEO_MAX_PAGES': '7'}):
        assert setting_text('SEO_MAX_PAGES') == '7'
        assert setting_is_overridden('SEO_MAX_PAGES')


def test_an_empty_override_is_a_value_unless_empty_means_default():
    with mock.patch.dict(os.environ, {'SEO_KEYWORD_LANGUAGE': '', 'SEO_MAX_PAGES': ''}):
        assert setting_text('SEO_KEYWORD_LANGUAGE') == ''
        assert setting_text('SEO_KEYWORD_LANGUAGE', empty_means_default=True) == config.SEO_KEYWORD_LANGUAGE
        assert setting_is_overridden('SEO_MAX_PAGES')
        with pytest.raises(ValueError):
            setting_int('SEO_MAX_PAGES')                                   # the same as int(os.getenv(name, '200'))
        assert setting_int('SEO_MAX_PAGES', empty_means_default=True) == config.SEO_MAX_PAGES


def test_numbers():
    with mock.patch.dict(os.environ, {}, clear=True):
        assert setting_int('SEO_MAX_PAGES') == config.SEO_MAX_PAGES
        assert setting_float('SEO_KEYWORD_SAME_INTENT') == config.SEO_KEYWORD_SAME_INTENT
        assert setting_int('SEO_KEYWORD_MAX_SPEND') is None
    with mock.patch.dict(os.environ, {'SEO_MAX_PAGES': '12', 'SEO_KEYWORD_SAME_INTENT': '0.25'}):
        assert setting_int('SEO_MAX_PAGES') == 12
        assert setting_float('SEO_KEYWORD_SAME_INTENT') == 0.25
    with mock.patch.dict(os.environ, {'SEO_MAX_PAGES': 'many'}), pytest.raises(ValueError):
        setting_int('SEO_MAX_PAGES')


def test_setting_flag_off_words_and_blank_means_configured():
    for value, expected in [('0', False), ('false', False), (' NO ', False), ('off', False), ('1', True),
                            ('yes', True), ('anything', True)]:
        with mock.patch.dict(os.environ, {'SEO_CHECK_LINKS': value}):
            assert setting_flag('SEO_CHECK_LINKS') is expected, value
    for blank in ('', '  '):
        with mock.patch.dict(os.environ, {'SEO_CHECK_LINKS': blank, 'SEO_SANDBOX_REUSE': blank}):
            assert setting_flag('SEO_CHECK_LINKS') is True and setting_flag('SEO_SANDBOX_REUSE') is False
    with mock.patch.dict(os.environ, {}, clear=True):
        assert setting_flag('SEO_CHECK_LINKS') is config.SEO_CHECK_LINKS


def test_setting_flag_where_empty_means_off():
    for value, expected in [('', False), ('0', False), ('false', False), ('False', False), ('no', True),
                            ('1', True), ('auto', True)]:
        with mock.patch.dict(os.environ, {'SEO_LIGHTHOUSE': value}):
            assert setting_flag_where_empty_means_off('SEO_LIGHTHOUSE') is expected, value
    with mock.patch.dict(os.environ, {}, clear=True):
        assert setting_flag_where_empty_means_off('SEO_LIGHTHOUSE') is True       # 'auto'
        assert setting_flag_where_empty_means_off('SEO_RENDER') is False


def test_readers_can_read_a_given_environment_instead_of_the_process_one():
    with mock.patch.dict(os.environ, {'SEO_RUN_ID': 'from-process'}):
        assert setting_text('SEO_RUN_ID', environment={'SEO_RUN_ID': 'given'}) == 'given'
        assert setting_text('SEO_RUN_ID', environment={}) is None
        assert setting_flag('SEO_OBSERVABILITY', environment={'SEO_OBSERVABILITY': '0'}) is False
        assert env_config.github_token({'GITHUB_TOKEN': 'given'}) == 'given'


def test_unknown_names_are_refused():
    with pytest.raises(KeyError, match='unknown setting'):
        setting_text('SEO_NO_SUCH_SETTING')
    with pytest.raises(KeyError, match='unknown setting'):
        setting_default('OPENROUTER_API_KEY')                       # a credential is not a setting
    with pytest.raises(KeyError, match='unknown credential'):
        env_config.credential_value('SEO_MAX_PAGES')


def test_setting_names_are_the_upper_case_constants_and_never_credentials():
    constants = [name for name in vars(config) if name.isupper() and not name.startswith('_')]
    helpers = {'SETTING_NAMES', 'SWITCH_OFF_WORDS', 'SWITCH_OFF_VALUES_WHERE_EMPTY_MEANS_OFF'}
    assert sorted(config.SETTING_NAMES) == sorted(set(constants) - helpers)
    assert not set(config.SETTING_NAMES) & set(env_config.CREDENTIAL_ENV_NAMES)
    secret_words = ('KEY', 'TOKEN', 'SECRET', 'PASSWORD', 'USERNAME', 'LOGIN')
    assert [name for name in config.SETTING_NAMES if any(word in name.split('_') for word in secret_words)] == []


# ---------------------------------------------------------------- utils/env_config.py credentials
def test_there_is_one_accessor_per_credential():
    environment = {name: 'value-of-' + name for name in env_config.CREDENTIAL_ENV_NAMES}
    read = {accessor(environment): name for name, accessor in ACCESSORS.items()}
    assert sorted(read) == sorted(environment.values())


def test_every_credential_accessor_reads_the_environment_at_call_time():
    for name, accessor in ACCESSORS.items():
        values = {}
        for value in ('first', 'second'):
            with mock.patch.dict(os.environ, {credential: value + '-' + credential
                                              for credential in env_config.CREDENTIAL_ENV_NAMES}):
                values[value] = accessor()
        assert values['first'].startswith('first-') and values['second'].startswith('second-'), name
        with mock.patch.dict(os.environ, {}, clear=True):
            assert accessor() is None, name
        with mock.patch.dict(os.environ, {values['first'].split('-', 1)[1]: ''}, clear=True):
            assert accessor() == '', name                                   # returned as written


def test_env_example_lists_exactly_the_credentials():
    lines = (REPO_ROOT / '.env.example').read_text().splitlines()
    names = [line.split('=', 1)[0] for line in lines if line and not line.startswith('#')]
    assert names == list(env_config.CREDENTIAL_ENV_NAMES)


def test_project_env_file_is_the_repository_dot_env():
    assert env_config.PROJECT_ENV_FILE == REPO_ROOT / '.env'


def test_drop_blank_env_removes_only_matching_empty_values():
    with mock.patch.dict(os.environ, {'SEO_KEYWORD_TIER': '', 'SEO_KEYWORD_MAX_PAGES': '3', 'SEO_EVAL_ONLY': ''}):
        env_config.drop_blank_env(prefixes=('SEO_KEYWORD_',))
        assert 'SEO_KEYWORD_TIER' not in os.environ
        assert os.environ['SEO_KEYWORD_MAX_PAGES'] == '3' and os.environ['SEO_EVAL_ONLY'] == ''


def test_the_container_gets_every_credential_except_the_smtp_login():
    environment = {name: 'value-of-' + name for name in env_config.CREDENTIAL_ENV_NAMES}
    with mock.patch.dict(os.environ, environment, clear=True):
        forwarded = main.forward_env()
    smtp = {'SEO_OFFPAGE_SMTP_USERNAME', 'SEO_OFFPAGE_SMTP_PASSWORD'}
    assert {name for name in env_config.CREDENTIAL_ENV_NAMES if forwarded.get(name) == environment[name]} \
        == set(env_config.CREDENTIAL_ENV_NAMES) - smtp


def test_a_setting_that_is_not_overridden_is_not_forwarded():
    """The container reads the same utils/config.py; only a non-empty override travels."""
    with mock.patch.dict(os.environ, {'GITHUB_TOKEN': 't', 'SEO_MAX_PAGES': '9', 'SEO_GAP_WORKERS': ''}, clear=True):
        forwarded = main.forward_env()
    assert forwarded['SEO_MAX_PAGES'] == '9'
    assert 'SEO_GAP_WORKERS' not in forwarded and 'SEO_MEASURE_WORKERS' not in forwarded
