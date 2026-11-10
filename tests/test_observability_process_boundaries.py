"""One run = one run id, one run folder, one trace, across the host, the two container phases and the stage CLIs.

    host (main.py)                  picks the run id, forwards the observability settings, rewrites a localhost
                                    Langfuse address for the container
    host_side_sandbox_runner.py     gives each phase its own environment and copies the run folder to the host
    container_run_folder_collector  treats what comes out of the container as hostile input
    container_phase_entrypoint.py   runs every phase inside one observed run
    stage CLIs                      run their workflow inside one observed run

No Docker, no network: the sandbox is a fake command runner and AgentRunObservability is replaced by a recorder.
"""

from contextlib import contextmanager, redirect_stdout
import io
import os
from pathlib import Path
import re
import subprocess
import tarfile
import tempfile
import unittest
from unittest.mock import Mock, patch

from seo_agents import main as cli
from seo_agents.codebase_exploration import exploration_command_line
from seo_agents.docker_sandbox import container_phase_entrypoint, container_run_folder_collector
from seo_agents.docker_sandbox.command_runners import docker_container_command_runner
from seo_agents.docker_sandbox.command_runners.command_result import CommandResult
from seo_agents.docker_sandbox.command_runners.docker_container_command_runner import DockerContainerCommandRunner
from seo_agents.docker_sandbox.command_runners.local_shell_command_runner import LocalShellCommandRunner
from seo_agents.docker_sandbox.container_host_access import DOCKER_RUN_HOST_GATEWAY_FLAG, url_reachable_from_container
from seo_agents.docker_sandbox.container_phase_entrypoint import ContainerRequest
from seo_agents.docker_sandbox.container_run_folder_collector import CONTAINER_RUN_LOG_DIR, ContainerRunFolderCollector
from seo_agents.docker_sandbox.container_runtime_provisioner import RUNTIME_MARKER
from seo_agents.docker_sandbox.host_side_sandbox_runner import (HostSideSandboxRunner, collect_agent_run_folder,
                                                                phase_environments, run_pipeline_in_sandbox)
from seo_agents.external_service_clients.langfuse_tracing.langfuse_settings import DEFAULT_LANGFUSE_HOST
from seo_agents.keyword_research import __main__ as keyword_research_cli
from seo_agents.off_page_seo import __main__ as off_page_seo_cli
from seo_agents.seo_optimization import __main__ as seo_optimization_cli

RUN_ID = '20261110T091502Z-3f9a1c2b'
RUN_ID_PATTERN = re.compile(r'^\d{8}T\d{6}Z-[0-9a-f]{8}$')
OBSERVABILITY_CLASS = 'seo_agents.agent_observability.agent_run_observability.AgentRunObservability'

HOST_ENVIRONMENT = {
    'GITHUB_TOKEN': 'ghp_token', 'OPENROUTER_API_KEY': 'or-key', 'TYPESAFE_API_KEY': 'ts-key',
    'LANGFUSE_PUBLIC_KEY': 'pk-lf-1', 'LANGFUSE_SECRET_KEY': 'sk-lf-1', 'LANGFUSE_HOST': 'http://localhost:3000',
    'LANGFUSE_TRACING_ENVIRONMENT': 'local', 'SEO_LANGFUSE': '1',
    'SEO_OBSERVABILITY': '1', 'SEO_RUN_LOG_CONSOLE': '0', 'SEO_RUN_LOG_PROMPTS': '0', 'SEO_RUN_LOG_PAYLOAD_CHARS': '500',
    'SEO_RUN_LOG_DIR': '/Users/someone/host/only/path', 'SEO_RUN_ARTIFACTS_DIR': '/Users/someone/artifacts',
    'SEO_EVALS': '1', 'SEO_EVAL_LLM_JUDGE': '0', 'SEO_EVAL_JUDGE_TIER': 'mid',
    'SEO_OFFPAGE_SMTP_PASSWORD': 'smtp-secret', 'AWS_SECRET_ACCESS_KEY': 'unrelated', 'HOME': '/Users/someone',
}


def forwarded(environment):
    with patch.dict(os.environ, environment, clear=True):
        return cli.forward_env()


# ---------------------------------------------------------------------- the host's address, seen from the container
class ContainerHostAccessTests(unittest.TestCase):
    def test_loopback_addresses_become_host_docker_internal_with_the_same_scheme_and_port(self):
        cases = {
            'http://localhost:3000': 'http://host.docker.internal:3000',
            'http://127.0.0.1:3000': 'http://host.docker.internal:3000',
            'http://0.0.0.0:3000/': 'http://host.docker.internal:3000/',
            'https://LOCALHOST:8443/langfuse?x=1': 'https://host.docker.internal:8443/langfuse?x=1',
            'http://localhost': 'http://host.docker.internal',
            'http://[::1]:3000': 'http://host.docker.internal:3000',
            'http://user:pw@localhost:3000': 'http://user:pw@host.docker.internal:3000',
        }
        for url, expected in cases.items():
            with self.subTest(url=url):
                self.assertEqual(url_reachable_from_container(url), expected)

    def test_every_other_address_is_left_alone(self):
        for url in ('http://langfuse.internal:3000', 'https://cloud.langfuse.com', 'http://192.168.1.20:3000',
                    'http://host.docker.internal:3000', 'http://localhost.example.com:3000', 'http://mylocalhost:3000',
                    'localhost:3000', 'not a url', '', 'http://localhost:port'):
            with self.subTest(url=url):
                self.assertEqual(url_reachable_from_container(url), url)

    def test_docker_run_names_the_host_gateway_before_the_image(self):
        self.assertEqual(DOCKER_RUN_HOST_GATEWAY_FLAG, '--add-host=host.docker.internal:host-gateway')
        for reuse in (False, True):
            command = docker_container_command_runner.docker_run_command('seo-agents-abc', reuse=reuse, env={})
            self.assertIn(DOCKER_RUN_HOST_GATEWAY_FLAG, command)
            self.assertLess(command.index(DOCKER_RUN_HOST_GATEWAY_FLAG), command.index(docker_container_command_runner.IMAGE))
            self.assertEqual(command[-3:], [docker_container_command_runner.IMAGE, 'sleep', 'infinity'])

    def test_a_reused_container_reinstalls_dependencies_for_langfuse(self):
        self.assertTrue(RUNTIME_MARKER.endswith('_v4'))


# ---------------------------------------------------------------------- what the host forwards
class ForwardedEnvironmentTests(unittest.TestCase):
    def test_observability_evaluation_and_langfuse_settings_reach_the_container(self):
        env = forwarded(HOST_ENVIRONMENT)
        for name in ('SEO_OBSERVABILITY', 'SEO_RUN_LOG_CONSOLE', 'SEO_RUN_LOG_PROMPTS', 'SEO_RUN_LOG_PAYLOAD_CHARS',
                     'SEO_EVALS', 'SEO_EVAL_LLM_JUDGE', 'SEO_EVAL_JUDGE_TIER', 'SEO_LANGFUSE', 'LANGFUSE_PUBLIC_KEY',
                     'LANGFUSE_SECRET_KEY', 'LANGFUSE_TRACING_ENVIRONMENT'):
            self.assertEqual(env[name], HOST_ENVIRONMENT[name], name)

    def test_host_only_and_unrelated_values_are_not_forwarded(self):
        env = forwarded(HOST_ENVIRONMENT)
        for name in ('SEO_RUN_ARTIFACTS_DIR', 'SEO_OFFPAGE_SMTP_PASSWORD', 'AWS_SECRET_ACCESS_KEY', 'HOME'):
            self.assertNotIn(name, env)
        self.assertNotIn('/Users/someone', ' '.join(env.values()))

    def test_the_container_always_logs_into_its_own_folder(self):
        self.assertEqual(forwarded(HOST_ENVIRONMENT)['SEO_RUN_LOG_DIR'], '/tmp/seo_agent_runs')
        self.assertEqual(forwarded({'GITHUB_TOKEN': 't'})['SEO_RUN_LOG_DIR'], CONTAINER_RUN_LOG_DIR)

    def test_a_run_id_is_generated_once_per_run_or_taken_from_the_caller(self):
        generated = forwarded({'GITHUB_TOKEN': 't'})['SEO_RUN_ID']
        self.assertRegex(generated, RUN_ID_PATTERN)
        self.assertEqual(forwarded({'GITHUB_TOKEN': 't', 'SEO_RUN_ID': RUN_ID})['SEO_RUN_ID'], RUN_ID)
        self.assertEqual(cli.run_id_for_this_run({'SEO_RUN_ID': '  ' + RUN_ID + ' '}), RUN_ID)
        self.assertRegex(cli.run_id_for_this_run({'SEO_RUN_ID': '   '}), RUN_ID_PATTERN)

    def test_a_localhost_langfuse_address_is_rewritten_for_the_container(self):
        self.assertEqual(forwarded(HOST_ENVIRONMENT)['LANGFUSE_HOST'], 'http://host.docker.internal:3000')
        both = forwarded({**HOST_ENVIRONMENT, 'LANGFUSE_BASE_URL': 'http://127.0.0.1:3100'})
        self.assertEqual((both['LANGFUSE_BASE_URL'], both['LANGFUSE_HOST']),
                         ('http://host.docker.internal:3100', 'http://host.docker.internal:3000'))
        remote = forwarded({**HOST_ENVIRONMENT, 'LANGFUSE_HOST': 'http://langfuse.lan:3000'})
        self.assertEqual(remote['LANGFUSE_HOST'], 'http://langfuse.lan:3000')

    def test_keys_without_an_address_get_the_default_address_in_container_form(self):
        environment = {key: value for key, value in HOST_ENVIRONMENT.items() if key != 'LANGFUSE_HOST'}
        self.assertEqual(forwarded(environment)['LANGFUSE_HOST'], 'http://host.docker.internal:3000')
        self.assertEqual(cli.DEFAULT_LANGFUSE_URL, DEFAULT_LANGFUSE_HOST)    # main.py's copy of the default stays in sync
        without_langfuse = forwarded({'GITHUB_TOKEN': 't'})
        self.assertFalse([name for name in without_langfuse if name.startswith('LANGFUSE_')])


# ---------------------------------------------------------------------- what each phase receives
class PhaseEnvironmentTests(unittest.TestCase):
    def test_publish_gets_the_token_the_pr_settings_and_the_run_log_settings_only(self):
        _, publish = phase_environments(forwarded({**HOST_ENVIRONMENT, 'SEO_RUN_ID': RUN_ID, 'SEO_PR_BRANCH': 'seo/x'}))
        self.assertEqual(publish, {'GITHUB_TOKEN': 'ghp_token', 'SEO_PR_BRANCH': 'seo/x', 'SEO_RUN_ID': RUN_ID,
                                   'SEO_RUN_LOG_DIR': '/tmp/seo_agent_runs', 'SEO_OBSERVABILITY': '1',
                                   'SEO_RUN_LOG_CONSOLE': '0'})

    def test_the_github_token_never_reaches_analyze_and_no_other_credential_reaches_publish(self):
        analyze, publish = phase_environments(forwarded({**HOST_ENVIRONMENT, 'GH_TOKEN': 'gh-token'}))
        self.assertNotIn('GITHUB_TOKEN', analyze)
        self.assertNotIn('GH_TOKEN', analyze)
        self.assertNotIn('ghp_token', analyze.values())
        for name in publish:
            self.assertFalse(name.startswith(('LANGFUSE_', 'OPENROUTER_', 'TYPESAFE_', 'LANGSMITH_', 'DATAFORSEO_',
                                              'SEO_EVAL')), name)
        for secret in ('or-key', 'ts-key', 'pk-lf-1', 'sk-lf-1'):
            self.assertNotIn(secret, publish.values())
        # analyze is where the model and Langfuse are used
        self.assertEqual((analyze['OPENROUTER_API_KEY'], analyze['LANGFUSE_SECRET_KEY'], analyze['LANGFUSE_HOST']),
                         ('or-key', 'sk-lf-1', 'http://host.docker.internal:3000'))

    def test_both_phases_share_the_run_id_and_the_run_folder(self):
        analyze, publish = phase_environments(forwarded(HOST_ENVIRONMENT))
        self.assertRegex(analyze['SEO_RUN_ID'], RUN_ID_PATTERN)
        self.assertEqual((analyze['SEO_RUN_ID'], analyze['SEO_RUN_LOG_DIR']),
                         (publish['SEO_RUN_ID'], publish['SEO_RUN_LOG_DIR']))

    def test_without_observability_settings_publish_is_unchanged(self):
        _, publish = phase_environments({'GITHUB_TOKEN': 't', 'OPENROUTER_API_KEY': 'k'})
        self.assertEqual(publish, {'GITHUB_TOKEN': 't'})


# ---------------------------------------------------------------------- the host runner: phases, then the copy
class RecordingCollector:
    def __init__(self):
        self.calls = []

    def collect(self, sandbox, run_id):
        self.calls.append(run_id)
        return Path('/host/seo_agent_runs') / run_id


def phase_sandbox(exit_codes=(0, 0)):
    """A sandbox whose two phases print their marker and exit with the given codes; records each phase's env."""
    sandbox = Mock(spec=DockerContainerCommandRunner)
    sandbox.phase_environments = []
    codes = list(exit_codes)

    def run(command, env=None, *, stream=False):
        sandbox.phase_environments.append(env)
        marker = 'SEO_BUNDLE=/opt/b.json' if ' analyze ' in command else 'SEO_PR_URL=https://github.com/a/b/pull/1'
        return CommandResult(marker + '\n', '', codes.pop(0))

    sandbox.run.side_effect = run
    return sandbox


@contextmanager
def provisioning_skipped():
    with patch('seo_agents.docker_sandbox.host_side_sandbox_runner.ensure_container_runtime'), \
            patch('seo_agents.docker_sandbox.host_side_sandbox_runner.sync_sources'), redirect_stdout(io.StringIO()):
        yield


class HostSideRunnerTests(unittest.TestCase):
    ENV = {'GITHUB_TOKEN': 't', 'OPENROUTER_API_KEY': 'k', 'LANGFUSE_PUBLIC_KEY': 'pk', 'LANGFUSE_SECRET_KEY': 'sk',
           'SEO_RUN_ID': RUN_ID, 'SEO_RUN_LOG_DIR': CONTAINER_RUN_LOG_DIR}

    def test_the_run_folder_is_collected_after_both_phases(self):
        sandbox, collector = phase_sandbox(), RecordingCollector()
        with provisioning_skipped():
            url = HostSideSandboxRunner(collector).run(sandbox, 'https://github.com/a/b', env=self.ENV)
        self.assertEqual(url, 'https://github.com/a/b/pull/1')
        self.assertEqual(collector.calls, [RUN_ID])
        analyze_env, publish_env = sandbox.phase_environments
        self.assertNotIn('GITHUB_TOKEN', analyze_env)
        self.assertEqual(analyze_env['SEO_RUN_ID'], RUN_ID)
        self.assertEqual(publish_env, {'GITHUB_TOKEN': 't', 'SEO_RUN_ID': RUN_ID, 'SEO_RUN_LOG_DIR': CONTAINER_RUN_LOG_DIR})

    def test_the_run_folder_is_collected_when_a_phase_fails_and_the_failure_is_unchanged(self):
        for exit_codes, message in (((1, 0), 'Container analysis failed (exit 1)'),
                                    ((0, 3), 'Container publish failed (exit 3)')):
            with self.subTest(exit_codes=exit_codes):
                sandbox, collector = phase_sandbox(exit_codes), RecordingCollector()
                with provisioning_skipped(), self.assertRaisesRegex(RuntimeError, re.escape(message)):
                    run_pipeline_in_sandbox(sandbox, 'https://github.com/a/b', env=self.ENV, run_folder_collector=collector)
                self.assertEqual(collector.calls, [RUN_ID])

    def test_nothing_is_collected_without_a_run_id_or_with_observability_off(self):
        collector = RecordingCollector()
        self.assertIsNone(collect_agent_run_folder(Mock(), {}, collector))
        self.assertIsNone(collect_agent_run_folder(Mock(), {'SEO_RUN_ID': RUN_ID, 'SEO_OBSERVABILITY': '0'}, collector))
        self.assertEqual(collector.calls, [])
        self.assertEqual(collect_agent_run_folder(Mock(), {'SEO_RUN_ID': RUN_ID}, collector),
                         Path('/host/seo_agent_runs') / RUN_ID)


# ---------------------------------------------------------------------- copying the run folder out of the container
def tar_bytes(build):
    """A tar archive in memory; `build(archive)` adds the entries."""
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode='w') as archive:
        build(archive)
    return buffer.getvalue()


def add_file(archive, name, content=b'{}'):
    member = tarfile.TarInfo(name)
    member.size = len(content)
    archive.addfile(member, io.BytesIO(content))


def add_special(archive, name, entry_type, linkname=''):
    member = tarfile.TarInfo(name)
    member.type, member.linkname = entry_type, linkname
    archive.addfile(member)


class FakeSandbox:
    """A command runner whose container holds one tar archive of the run folder (or no run folder at all)."""

    def __init__(self, archive=None, folder_exists=True, tar_succeeds=True):
        self.archive, self.folder_exists, self.tar_succeeds = archive, folder_exists, tar_succeeds
        self.commands, self.reads = [], []

    def run(self, command, env=None):
        self.commands.append(command)
        if command.startswith('test -d '):
            return CommandResult('', '', 0 if self.folder_exists else 1)
        if command.startswith('tar '):
            return CommandResult('', '' if self.tar_succeeds else 'tar: disk full', 0 if self.tar_succeeds else 2)
        return CommandResult('', '', 0)

    def read(self, path, max_bytes=None):
        self.reads.append((path, max_bytes))
        if isinstance(self.archive, Exception):
            raise self.archive
        return self.archive if max_bytes is None else self.archive[:max_bytes]


class ContainerRunFolderCollectorTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.root = Path(self.directory.name)
        self.host_runs = self.root / 'seo_agent_runs'
        self.lines = []
        patcher = patch.object(container_run_folder_collector, 'log', self.lines.append)
        patcher.start()
        self.addCleanup(patcher.stop)

    def collector(self, max_bytes=1024 * 1024):
        return ContainerRunFolderCollector(self.host_runs, max_bytes=max_bytes)

    def files_on_host(self):
        return sorted(path.relative_to(self.root).as_posix() for path in self.root.rglob('*') if not path.is_dir())

    def test_the_run_folder_lands_under_the_run_id_and_the_path_is_logged(self):
        def build(archive):
            add_special(archive, '.', tarfile.DIRTYPE)
            add_file(archive, './agent_run_log.jsonl', b'{"sequence": 1}\n')
            add_special(archive, './evaluation', tarfile.DIRTYPE)
            add_file(archive, './evaluation/evaluation_report.json', b'{"overall_score": 0.9}')

        sandbox = FakeSandbox(tar_bytes(build))
        destination = self.collector().collect(sandbox, RUN_ID)
        self.assertEqual(destination, self.host_runs / RUN_ID)
        self.assertEqual((destination / 'agent_run_log.jsonl').read_bytes(), b'{"sequence": 1}\n')
        self.assertEqual((destination / 'evaluation' / 'evaluation_report.json').read_text(), '{"overall_score": 0.9}')
        self.assertEqual(len(self.lines), 1)
        self.assertIn(str(destination.resolve()), self.lines[0])
        self.assertIn('2 files', self.lines[0])
        self.assertNotIn('WARNING', self.lines[0])
        self.assertEqual(sandbox.commands[0], 'test -d /tmp/seo_agent_runs/' + RUN_ID)
        self.assertIn('tar -C /tmp/seo_agent_runs/' + RUN_ID + ' -cf ', sandbox.commands[1])
        self.assertTrue(sandbox.commands[-1].startswith('rm -f '))          # the archive is removed from the container
        self.assertEqual(sandbox.reads[0][1], 1024 * 1024 + 1)              # never reads more than the limit (+1)

    def test_a_missing_run_folder_is_one_plain_line_and_none(self):
        sandbox = FakeSandbox(folder_exists=False)
        self.assertIsNone(self.collector().collect(sandbox, RUN_ID))
        self.assertEqual(len(self.lines), 1)
        self.assertIn('nothing to copy', self.lines[0])
        self.assertEqual(sandbox.reads, [])
        self.assertFalse(self.host_runs.exists())

    def test_links_devices_and_escaping_paths_are_skipped_and_never_touch_the_host(self):
        outside = self.root / 'outside.txt'
        outside.write_text('host file')

        def build(archive):
            add_file(archive, './agent_run_log.jsonl', b'ok')
            add_special(archive, './link_to_host_file', tarfile.SYMTYPE, str(outside))
            add_special(archive, './link_to_etc', tarfile.SYMTYPE, '/etc')
            add_file(archive, './link_to_etc/passwd', b'written through a link?')
            add_special(archive, './hard_link', tarfile.LNKTYPE, 'agent_run_log.jsonl')
            add_special(archive, './device', tarfile.CHRTYPE)
            add_special(archive, './pipe', tarfile.FIFOTYPE)
            add_file(archive, '../escaped.txt', b'outside the run folder')
            add_file(archive, '../../' + self.root.name + '/escaped_twice.txt', b'outside')
            add_file(archive, 'nested/../../escaped_nested.txt', b'outside')
            add_file(archive, '/absolute.txt', b'made relative')

        destination = self.collector().collect(FakeSandbox(tar_bytes(build)), RUN_ID)
        self.assertEqual(outside.read_text(), 'host file')
        self.assertEqual(self.files_on_host(), [
            'outside.txt',
            'seo_agent_runs/' + RUN_ID + '/absolute.txt',                   # an absolute name is kept INSIDE the folder
            'seo_agent_runs/' + RUN_ID + '/agent_run_log.jsonl',
            'seo_agent_runs/' + RUN_ID + '/link_to_etc/passwd',             # a real folder: the symlink was never made
        ])
        self.assertFalse(any(path.is_symlink() for path in destination.rglob('*')))
        self.assertIn('8 unsafe entries skipped', self.lines[0])            # 2 symlinks, hard link, device, pipe, 3 paths

    def test_a_symlink_already_on_the_host_is_not_written_through(self):
        target = self.root / 'host_secret.txt'
        target.write_text('unchanged')
        destination = self.host_runs / RUN_ID
        destination.mkdir(parents=True)
        (destination / 'agent_run_log.jsonl').symlink_to(target)
        self.collector().collect(FakeSandbox(tar_bytes(lambda archive: add_file(archive, './agent_run_log.jsonl', b'new'))),
                                 RUN_ID)
        self.assertEqual(target.read_text(), 'unchanged')
        self.assertIn('1 unsafe entries skipped', self.lines[0])

    def test_an_oversize_run_folder_copies_nothing(self):
        big = tar_bytes(lambda archive: add_file(archive, './agent_run_log.jsonl', b'x' * 50_000))
        self.assertIsNone(self.collector(max_bytes=20_000).collect(FakeSandbox(big), RUN_ID))
        self.assertEqual(len(self.lines), 1)
        self.assertTrue(self.lines[0].startswith('WARNING'))
        self.assertIn('larger than 20000 bytes', self.lines[0])
        self.assertEqual(self.files_on_host(), [])

    def test_files_that_unpack_larger_than_the_limit_are_refused_before_anything_is_written(self):
        # a sparse file unpacks to more bytes than its archive holds, so the files are measured as well as the archive
        archive = tar_bytes(lambda archive: add_file(archive, './agent_run_log.jsonl', b'x' * 5000))
        with self.assertRaisesRegex(container_run_folder_collector.RunFolderNotCollected,
                                    'its files are larger than 100 bytes'):
            self.collector(max_bytes=100).unpack_regular_files(archive, self.host_runs / RUN_ID)
        self.assertEqual(self.files_on_host(), [])

    def test_a_run_id_that_is_not_a_plain_folder_name_is_refused_before_any_command(self):
        for run_id in ('../../etc', 'a/b', '..', '', 'run id; rm -rf /', '$(id)'):
            with self.subTest(run_id=run_id):
                sandbox = FakeSandbox(tar_bytes(lambda archive: add_file(archive, './x')))
                self.assertIsNone(self.collector().collect(sandbox, run_id))
                self.assertEqual((sandbox.commands, sandbox.reads), ([], []))
        self.assertEqual(self.files_on_host(), [])

    def test_a_failure_in_the_sandbox_is_one_warning_never_an_exception(self):
        for sandbox, expected in ((FakeSandbox(b'', tar_succeeds=False), 'tar failed in the sandbox: tar: disk full'),
                                  (FakeSandbox(subprocess.CalledProcessError(1, 'docker exec')), 'CalledProcessError'),
                                  (FakeSandbox(b'this is not a tar archive'), 'ReadError')):
            with self.subTest(expected=expected):
                del self.lines[:]
                self.assertIsNone(self.collector().collect(sandbox, RUN_ID))
                self.assertEqual(len(self.lines), 1)
                self.assertTrue(self.lines[0].startswith('WARNING'))
                self.assertIn(expected, self.lines[0])

    def test_the_host_folder_defaults_to_seo_run_artifacts_dir_then_seo_agent_runs(self):
        with patch.dict(os.environ, {'SEO_RUN_ARTIFACTS_DIR': '/data/runs'}):
            self.assertEqual(ContainerRunFolderCollector().host_runs_dir, Path('/data/runs'))
        with patch.dict(os.environ, {}, clear=True):
            self.assertEqual(ContainerRunFolderCollector().host_runs_dir, Path('seo_agent_runs'))

    def test_real_tar_and_the_local_runner_round_trip(self):
        """The commands the collector sends are real shell: run them with the local runner against a temp folder."""
        container_runs = self.root / 'container' / 'seo_agent_runs'
        run_folder = container_runs / RUN_ID
        (run_folder / 'evaluation').mkdir(parents=True)
        (run_folder / 'agent_run_log.jsonl').write_text('{"sequence": 1}\n')
        (run_folder / 'evaluation' / 'report.md').write_text('# report')
        (run_folder / 'link').symlink_to('/etc/hosts')
        archive_dir = self.root / 'container' / 'opt'
        archive_dir.mkdir()
        # COPYFILE_DISABLE: macOS tar would add '._name' companion files; the container's GNU tar has no such thing
        with patch.object(container_run_folder_collector, 'CONTAINER_ARCHIVE_DIR', str(archive_dir)), \
                patch.dict(os.environ, {'COPYFILE_DISABLE': '1'}):
            destination = ContainerRunFolderCollector(self.host_runs, container_runs_dir=str(container_runs)).collect(
                LocalShellCommandRunner(), RUN_ID)
        self.assertEqual(sorted(path.relative_to(destination).as_posix() for path in destination.rglob('*') if path.is_file()),
                         ['agent_run_log.jsonl', 'evaluation/report.md'])
        self.assertFalse((destination / 'link').exists())
        self.assertEqual(list(archive_dir.iterdir()), [])                   # the temporary archive was removed
        self.assertIn('1 unsafe entries skipped', self.lines[0])


class CommandRunnerReadTests(unittest.TestCase):
    def test_the_local_runner_reads_whole_files_or_a_prefix(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'data.bin'
            path.write_bytes(b'0123456789')
            self.assertEqual(LocalShellCommandRunner().read(str(path)), b'0123456789')
            self.assertEqual(LocalShellCommandRunner().read(str(path), max_bytes=4), b'0123')
            with self.assertRaises(OSError):
                LocalShellCommandRunner().read(str(path) + '.missing')

    def test_the_docker_runner_reads_through_docker_exec_and_stops_at_the_limit(self):
        seen = []

        def fake_run(command, capture_output=True, check=False):
            seen.append((command, check))
            return Mock(stdout=b'bytes')

        with patch.object(docker_container_command_runner.subprocess, 'run', side_effect=fake_run):
            runner = DockerContainerCommandRunner('c1')
            self.assertEqual(runner.read('/opt/a file.tar'), b'bytes')
            self.assertEqual(runner.read('/opt/a file.tar', max_bytes=100), b'bytes')
        self.assertEqual(seen, [(['docker', 'exec', 'c1', 'cat', '--', '/opt/a file.tar'], True),
                                (['docker', 'exec', 'c1', 'head', '-c', '100', '--', '/opt/a file.tar'], True)])


# ---------------------------------------------------------------------- a recorder standing in for AgentRunObservability
class RecordingObservability:
    """Records observed_run() calls: name, phase, attributes, whether the block failed, and what ran inside."""

    def __init__(self):
        self.runs = []
        self.inside_a_run = False

    @contextmanager
    def observed_run(self, run_name, *, phase, attributes=None):
        record = {'run_name': run_name, 'phase': phase, 'attributes': attributes, 'error': None, 'finished': False}
        self.runs.append(record)
        self.inside_a_run = True
        try:
            yield
        except BaseException as error:
            record['error'] = error
            raise
        finally:
            self.inside_a_run = False
            record['finished'] = True


# ---------------------------------------------------------------------- the container entry point
class ContainerPhaseEntrypointTests(unittest.TestCase):
    def run_phase(self, argv, handlers, environment=None):
        """Run one phase with fake handlers and a recording observability; returns the observability."""
        observability = RecordingObservability()
        with patch.dict(container_phase_entrypoint.PHASE_HANDLERS, handlers), \
                patch.dict(os.environ, environment or {}, clear=True), redirect_stdout(io.StringIO()):
            container_phase_entrypoint.run_phase_inside_observed_run(ContainerRequest.from_argv(argv), observability)
        return observability

    def test_each_phase_runs_inside_one_observed_run_named_seo_pipeline(self):
        seen_inside = []
        for phase, argv in (('analyze', ['analyze', 'https://github.com/a/b', 'https://a.dev']),
                            ('publish', ['publish', 'https://github.com/a/b', '/opt/bundle.json']),
                            ('all', ['https://github.com/a/b'])):
            with self.subTest(phase=phase):
                holder = {}

                def handler(request, holder=holder):
                    seen_inside.append(holder['observability'].inside_a_run)
                    print('SEO_BUNDLE=/opt/b.json', flush=True)

                observability = RecordingObservability()
                holder['observability'] = observability
                with patch.dict(container_phase_entrypoint.PHASE_HANDLERS, {phase: handler}), \
                        redirect_stdout(io.StringIO()) as output:
                    container_phase_entrypoint.run_phase_inside_observed_run(ContainerRequest.from_argv(argv), observability)
                (run,) = observability.runs
                self.assertEqual((run['run_name'], run['phase'], run['error'], run['finished']),
                                 ('seo-pipeline', phase, None, True))
                self.assertEqual(run['attributes']['github_url'], 'https://github.com/a/b')
                self.assertEqual(output.getvalue(), 'SEO_BUNDLE=/opt/b.json\n')    # the marker line is unchanged
        self.assertEqual(seen_inside, [True, True, True])

    def test_run_attributes_describe_what_analyze_measures(self):
        observability = self.run_phase(['analyze', 'https://github.com/a/b', 'https://a.dev'], {'analyze': lambda r: None},
                                       {'SEO_BUILD': '1', 'SEO_RENDER': 'no'})
        self.assertEqual(observability.runs[0]['attributes'],
                         {'github_url': 'https://github.com/a/b', 'site_url': 'https://a.dev', 'build': True, 'render': False})
        from_env = self.run_phase(['analyze', 'https://github.com/a/b'], {'analyze': lambda r: None},
                                  {'SEO_SITE_URL': 'https://env.dev'})
        self.assertEqual(from_env.runs[0]['attributes']['site_url'], 'https://env.dev')
        publish = self.run_phase(['publish', 'https://github.com/a/b', '/opt/b.json'], {'publish': lambda r: None})
        self.assertEqual(publish.runs[0]['attributes'], {'github_url': 'https://github.com/a/b'})

    def test_a_failing_phase_is_recorded_on_the_run_and_raised_unchanged(self):
        failure = RuntimeError('pipeline step exploded')

        def failing(request):
            raise failure

        observability = RecordingObservability()
        with self.assertRaises(RuntimeError) as raised, redirect_stdout(io.StringIO()) as output, \
                patch(OBSERVABILITY_CLASS, return_value=observability), \
                patch.dict(container_phase_entrypoint.PHASE_HANDLERS, {'analyze': failing}):
            container_phase_entrypoint.main(['analyze', 'https://github.com/a/b'])
        self.assertIs(raised.exception, failure)
        self.assertIs(observability.runs[0]['error'], failure)
        self.assertTrue(observability.runs[0]['finished'])
        self.assertIn('START in-container analyze', output.getvalue())
        self.assertNotIn('DONE in-container', output.getvalue())            # as before: no DONE line after a failure

    def test_a_system_exit_from_a_phase_keeps_its_exit_code(self):
        def exiting(request):
            raise SystemExit('Bundle was produced for a different repository')

        observability = RecordingObservability()
        with self.assertRaises(SystemExit) as raised, redirect_stdout(io.StringIO()), \
                patch.dict(container_phase_entrypoint.PHASE_HANDLERS, {'publish': exiting}):
            container_phase_entrypoint.run_phase_inside_observed_run(
                ContainerRequest.from_argv(['publish', 'https://github.com/a/b', '/opt/b.json']), observability)
        self.assertEqual(raised.exception.code, 'Bundle was produced for a different repository')
        self.assertIs(observability.runs[0]['error'], raised.exception)

    def test_main_uses_agent_run_observability_and_a_usage_error_exits_before_any_run_starts(self):
        observability = RecordingObservability()
        with patch(OBSERVABILITY_CLASS, return_value=observability) as created, redirect_stdout(io.StringIO()) as output, \
                patch.dict(container_phase_entrypoint.PHASE_HANDLERS, {'analyze': lambda request: None}):
            container_phase_entrypoint.main(['analyze', 'https://github.com/a/b'])
            self.assertEqual([(run['run_name'], run['phase']) for run in observability.runs], [('seo-pipeline', 'analyze')])
            self.assertRegex(output.getvalue(), r'START in-container analyze[\s\S]*DONE in-container analyze')
            with self.assertRaises(SystemExit) as raised:
                container_phase_entrypoint.main(['analyze', 'not-a-url'])
        self.assertEqual(raised.exception.code, "Refusing malformed GitHub URL: 'not-a-url'")
        self.assertEqual(created.call_count, 1)
        self.assertEqual(len(observability.runs), 1)


# ---------------------------------------------------------------------- the stage CLIs
class StageCommandLineTests(unittest.TestCase):
    """Each stage CLI runs its workflow inside observed_run('<stage> cli', phase='cli'); output and exit codes stay."""

    def setUp(self):
        self.observability = RecordingObservability()
        for target in (OBSERVABILITY_CLASS, 'seo_agents.codebase_exploration.exploration_command_line.AgentRunObservability'):
            patcher = patch(target, return_value=self.observability)
            patcher.start()
            self.addCleanup(patcher.stop)
        for module in (keyword_research_cli, seo_optimization_cli, off_page_seo_cli):   # never load the real .env
            for name in ('load_env_files', 'drop_blank_env'):
                patcher = patch.object(module, name)
                patcher.start()
                self.addCleanup(patcher.stop)
        self.ran_inside_a_run = []

    def workflow_result(self, result):
        def run(*arguments, **keywords):
            self.ran_inside_a_run.append(self.observability.inside_a_run)
            return result
        return run

    def the_run(self):
        (run,) = self.observability.runs
        self.assertEqual(self.ran_inside_a_run, [True])
        self.assertEqual((run['phase'], run['error'], run['finished']), ('cli', None, True))
        return run

    def test_codebase_exploration(self):
        state = {'repo_context_path': '/site/seo_reports/repo_context.json', 'site_model_dir': '/site/seo_reports/site_model'}
        with patch.object(exploration_command_line, 'run_codebase_exploration', side_effect=self.workflow_result(state)), \
                redirect_stdout(io.StringIO()) as output:
            exit_code = exploration_command_line.main(['/site', '--site-url', 'https://a.dev', '--render'])
        self.assertEqual(exit_code, 0)
        self.assertEqual(output.getvalue(), '/site/seo_reports/repo_context.json\n/site/seo_reports/site_model\n')
        run = self.the_run()
        self.assertEqual(run['run_name'], 'codebase_exploration cli')
        self.assertEqual(run['attributes'], {'repo_path': '/site', 'site_url': 'https://a.dev', 'build': False, 'render': True})

    def test_keyword_research(self):
        state = {'written': {'out_dir': '/r/keywords', 'summary': {'pages_complete': 2}}}
        with patch('seo_agents.keyword_research.keyword_research_workflow.KeywordResearchWorkflow.run',
                   side_effect=self.workflow_result(state)), redirect_stdout(io.StringIO()) as output:
            self.assertIsNone(keyword_research_cli.main(['/r/seo_reports']))
        self.assertIn('keyword research output: /r/keywords (2 complete', output.getvalue())
        run = self.the_run()
        self.assertEqual(run['run_name'], 'keyword_research cli')
        self.assertEqual(run['attributes']['reports_dir'], '/r/seo_reports')

    def test_keyword_research_configuration_error_is_recorded_and_still_exits_with_its_message(self):
        from seo_agents.keyword_research.keyword_research_settings import KeywordResearchConfigError
        with patch('seo_agents.keyword_research.keyword_research_workflow.KeywordResearchWorkflow.run',
                   side_effect=KeywordResearchConfigError('OPENROUTER_API_KEY is not set')), \
                self.assertRaises(SystemExit) as raised, redirect_stdout(io.StringIO()):
            keyword_research_cli.main(['/r/seo_reports'])
        self.assertEqual(raised.exception.code, 'OPENROUTER_API_KEY is not set')
        self.assertIsInstance(self.observability.runs[0]['error'], KeywordResearchConfigError)

    def test_seo_optimization(self):
        state = {'written': {'out_dir': '/r/onpage'}}
        with patch.dict(os.environ, {'OPENROUTER_API_KEY': 'test-key'}), \
                patch('seo_agents.seo_optimization.seo_optimization_workflow.SeoOptimizationWorkflow.run',
                      side_effect=self.workflow_result(state)), redirect_stdout(io.StringIO()) as output:
            self.assertIsNone(seo_optimization_cli.main(['/r/seo_reports', '--site-url', 'https://a.dev']))
        self.assertIn('onpage output: /r/onpage', output.getvalue())
        run = self.the_run()
        self.assertEqual(run['run_name'], 'seo_optimization cli')
        self.assertEqual(run['attributes'], {'reports_dir': '/r/seo_reports', 'site_url': 'https://a.dev'})

    def test_off_page_seo_run_and_monitor(self):
        with patch('seo_agents.off_page_seo.off_page_seo_workflow.OffPageSeoWorkflow.run',
                   side_effect=self.workflow_result({'written': {'out_dir': '/r/offpage'}})), \
                redirect_stdout(io.StringIO()) as output:
            self.assertIsNone(off_page_seo_cli.main(['run', '/r/seo_reports']))
        self.assertIn('off-page output: /r/offpage', output.getvalue())
        run = self.the_run()
        self.assertEqual((run['run_name'], run['attributes']['command']), ('off_page_seo cli', 'run'))

        self.observability.runs.clear()
        del self.ran_inside_a_run[:]
        with patch('seo_agents.off_page_seo.off_page_seo_workflow.OffPageSeoWorkflow.run_monitoring',
                   side_effect=self.workflow_result({'monitoring_events': [1, 2]})), redirect_stdout(io.StringIO()) as output:
            self.assertIsNone(off_page_seo_cli.main(['monitor', '/r/seo_reports']))
        self.assertIn('off-page monitoring: 2 placement checks', output.getvalue())
        self.assertEqual(self.the_run()['attributes']['command'], 'monitor')

    def test_off_page_human_actions_are_not_logged_as_a_run(self):
        with patch.object(off_page_seo_cli, 'run_human_action') as human_action:
            self.assertIsNone(off_page_seo_cli.main(['list']))
        human_action.assert_called_once()
        self.assertEqual(self.observability.runs, [])


if __name__ == '__main__':
    unittest.main()
