"""ContainerRunFolderCollector: copy the agent run folder out of the sandbox container to the host.

The run log (agent_run_log.jsonl) and the evaluation report are written INSIDE the container, and a per-run container
is removed when the run ends. So after the phases the host copies the folder out:

    container   /tmp/seo_agent_runs/<run_id>/                               (CONTAINER_RUN_LOG_DIR)
    host        <SEO_RUN_ARTIFACTS_DIR or ./seo_agent_runs>/<run_id>/

How: `tar` packs the folder inside the container, CommandRunner.read() brings the archive to the host, and this
class unpacks it.

The container ran untrusted repository code, so the archive is treated as hostile input:
    - only regular files are unpacked: symlinks, hard links, devices and FIFOs are skipped, so nothing on the host
      is ever written "through" a link
    - every file goes through tarfile's 'data' filter, which refuses a path that would land outside the destination
    - at most MAX_RUN_FOLDER_BYTES are read from the container, and the files together may not be larger than that

Collecting never fails the run: whatever goes wrong becomes one WARNING line (the run log matters most after a
failed run, and it must not replace the error the run is already raising).
"""

import io
from pathlib import Path
import re
import shlex
import tarfile

from seo_agents.shared.errors.error_reporting import describe_error
from seo_agents.shared.workflow_support.step_logger import log
from seo_agents.utils import config
from seo_agents.utils.config import setting_text

CONTAINER_RUN_LOG_DIR = '/tmp/seo_agent_runs'     # SEO_RUN_LOG_DIR inside the container (main.py sets it)
CONTAINER_ARCHIVE_DIR = '/opt/seo_agents'         # root-owned; repository code cannot write here
DEFAULT_HOST_RUN_ARTIFACTS_DIR = config.SEO_RUN_ARTIFACTS_DIR  # relative to the folder `seo-agents` was started in
MAX_RUN_FOLDER_BYTES = 50 * 1024 * 1024

# A run id becomes a folder name on the host and part of a shell command, so it must be one plain path component.
PLAIN_RUN_ID = re.compile(r'^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$')


class RunFolderNotCollected(Exception):
    """Why the run folder was not copied (the text of the WARNING line)."""


class ContainerRunFolderCollector:
    """Copies <container_runs_dir>/<run_id>/ from the sandbox to <host_runs_dir>/<run_id>/ on the host."""

    def __init__(self, host_runs_dir=None, container_runs_dir=CONTAINER_RUN_LOG_DIR, max_bytes=MAX_RUN_FOLDER_BYTES):
        self.host_runs_dir = Path(host_runs_dir or setting_text('SEO_RUN_ARTIFACTS_DIR')
                                  or DEFAULT_HOST_RUN_ARTIFACTS_DIR)
        self.container_runs_dir = container_runs_dir
        self.max_bytes = max_bytes

    def collect(self, sandbox, run_id):
        """Copy the folder of run `run_id` to the host and log where it is. Returns the host folder, or None when
        nothing was copied. Never raises."""
        try:
            archive = self.packed_run_folder(sandbox, str(run_id))
            if archive is None:
                log('agent run folder: the sandbox has none for run ' + str(run_id) + ' (nothing to copy)')
                return None
            destination = self.host_runs_dir / str(run_id)
            copied, skipped = self.unpack_regular_files(archive, destination)
        except Exception as error:  # noqa: BLE001 - a missing copy of the log must never fail (or mask) the run
            log('WARNING: the agent run folder was not copied out of the sandbox: ' + describe_error(error, 300))
            return None
        log('agent run folder: ' + str(destination.resolve()) + ' (' + str(copied) + ' files'
            + (', ' + str(skipped) + ' unsafe entries skipped' if skipped else '') + ')')
        return destination

    def packed_run_folder(self, sandbox, run_id):
        """The run folder as tar bytes, or None when the container has no such folder."""
        if not PLAIN_RUN_ID.match(run_id):
            raise RunFolderNotCollected('run id ' + repr(run_id) + ' is not a plain folder name')
        folder = self.container_runs_dir.rstrip('/') + '/' + run_id
        if not sandbox.run('test -d ' + shlex.quote(folder)).success:
            return None
        archive_path = CONTAINER_ARCHIVE_DIR + '/agent_run_folder_' + run_id + '.tar'
        packed = sandbox.run('tar -C ' + shlex.quote(folder) + ' -cf ' + shlex.quote(archive_path) + ' .')
        if not packed.success:
            raise RunFolderNotCollected('tar failed in the sandbox: ' + (packed.stderr or packed.stdout or '')[-200:].strip())
        try:
            archive = sandbox.read(archive_path, max_bytes=self.max_bytes + 1)   # one byte more shows "too large"
        finally:
            sandbox.run('rm -f ' + shlex.quote(archive_path))
        if len(archive) > self.max_bytes:
            raise RunFolderNotCollected('it is larger than ' + str(self.max_bytes) + ' bytes')
        return archive

    def unpack_regular_files(self, archive_bytes, destination):
        """Write the regular files of the archive under `destination`; returns (files written, entries skipped)."""
        with tarfile.open(fileobj=io.BytesIO(archive_bytes), mode='r:') as archive:   # 'r:' = plain tar, never compressed
            members = archive.getmembers()
            files = [member for member in members if member.isreg()]
            if sum(member.size for member in files) > self.max_bytes:
                raise RunFolderNotCollected('its files are larger than ' + str(self.max_bytes) + ' bytes')
            destination.mkdir(parents=True, exist_ok=True)
            skipped = sum(1 for member in members if not member.isreg() and not member.isdir())
            copied = 0
            for member in files:
                try:
                    archive.extract(member, path=destination, filter='data')
                    copied += 1
                except tarfile.FilterError:   # a path that would leave the destination folder
                    skipped += 1
        return copied, skipped
