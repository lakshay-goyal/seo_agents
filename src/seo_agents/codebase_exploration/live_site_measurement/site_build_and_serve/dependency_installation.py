"""Install the repository's dependencies once (as SEO_BUILD_USER, credential-free env) with its own package manager.

    InstalledDependencyDirectories  the install dirs already installed in this process (PROCESS_INSTALLED_DEPENDENCY_DIRECTORIES)
    install_plan()                  where (package dir / workspace root) and with which manager dependencies are installed
    install_dependencies()          corepack enable when declared, then the manager's install command; remembered per process
"""

from __future__ import annotations

import json
from pathlib import Path
import shutil

from seo_agents.codebase_exploration.live_site_measurement.site_build_and_serve.credential_free_environment import build_identity, hand_over
from seo_agents.codebase_exploration.live_site_measurement.site_build_and_serve.package_managers import install_command, node_requirements, package_manager_spec, read_json, workspace_root
from seo_agents.codebase_exploration.live_site_measurement.site_build_and_serve.repository_process_runner import run_in_process_group
from seo_agents.utils.config import setting_text

class InstalledDependencyDirectories:
    """Install directories whose dependencies were already installed in this process (by the orchestrator's install
    step), so the build in build_and_serve does not install twice (`npm ci` would wipe node_modules and start over)."""

    def __init__(self):
        self.directories = set()

    def contains(self, install_dir):
        return str(install_dir) in self.directories

    def remember(self, install_dir):
        self.directories.add(str(install_dir))


PROCESS_INSTALLED_DEPENDENCY_DIRECTORIES = InstalledDependencyDirectories()   # shared by every install in this process


def install_plan(repo_path, fingerprint):
    """Where and with which package manager the repository's dependencies get installed."""
    root = Path(repo_path).resolve()
    package_dir = root / Path(fingerprint.get('package_json') or 'package.json').parent
    install_dir = workspace_root(package_dir, root) if fingerprint.get('package_json') else package_dir
    manager, manager_version = package_manager_spec(install_dir, fingerprint.get('package_manager'))
    return {'package_dir': package_dir, 'install_dir': install_dir, 'manager': manager,
            'manager_version': manager_version, 'requirements': node_requirements(package_dir, install_dir)}


def install_dependencies(repo_path, fingerprint, log, limitations, *, timeout=900, installed_directories=None):
    """Install the repository's dependencies (as SEO_BUILD_USER, credential-free env). True when installed,
    already installed, or nothing to install; False (with a limitation) when the install failed.
    installed_directories remembers what is installed (default: PROCESS_INSTALLED_DEPENDENCY_DIRECTORIES)."""
    if installed_directories is None:
        installed_directories = PROCESS_INSTALLED_DEPENDENCY_DIRECTORIES
    plan = install_plan(repo_path, fingerprint)
    install_dir, manager, requirements = plan['install_dir'], plan['manager'], plan['requirements']
    if requirements:
        log.append('node version requirement: ' + json.dumps(requirements))
    identity = build_identity()
    if identity:
        hand_over(install_dir, identity)
        log.append('install/build/preview run as unprivileged user ' + str(setting_text('SEO_BUILD_USER')))
    if not (fingerprint.get('package_json') and manager):
        return True
    if installed_directories.contains(install_dir):
        log.append('dependencies already installed in ' + str(install_dir))
        return True
    if read_json(install_dir / 'package.json').get('packageManager') and shutil.which('corepack'):
        run_in_process_group(['corepack', 'enable'], install_dir, 120, log)
    command = install_command(manager, install_dir, plan['manager_version'])
    if command and not run_in_process_group(command, install_dir, timeout, log):
        limitations.append('Dependency install failed' + (' (declared node ' + json.dumps(requirements) + ')' if requirements else '')
                           + '; source-only mode.')
        return False
    installed_directories.remember(install_dir)
    return True
