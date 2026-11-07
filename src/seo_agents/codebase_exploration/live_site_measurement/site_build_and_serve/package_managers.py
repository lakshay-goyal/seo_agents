"""Package managers: which one a repository uses (packageManager field, lockfiles), where it installs, and how.

    read_json()               package.json (or any JSON object file), {} when missing or invalid
    workspace_root()          monorepos install at the workspace root, not in the package directory
    package_manager_spec()    (manager, major version) from `packageManager` (corepack), else the detected one
    PackageManagerFactory     npm / pnpm / yarn / bun -> NpmPackageManager ... with install_command()
    install_command()         the install argv for one manager in one directory (None for an unknown manager)
    node_requirements()       .nvmrc / .node-version / engines.node, recorded to explain a failed build
"""

from __future__ import annotations

import json
from pathlib import Path
import re


def read_json(path):
    try:
        value = json.loads(Path(path).read_text(errors='ignore'))
        return value if isinstance(value, dict) else {}
    except (OSError, ValueError):
        return {}


LOCKFILES = ('package-lock.json', 'npm-shrinkwrap.json', 'pnpm-lock.yaml', 'yarn.lock', 'bun.lockb', 'bun.lock')


def workspace_root(package_dir, root):
    """Monorepos install at the workspace root (lockfile / workspaces / pnpm-workspace.yaml), not the package."""
    package_dir, root = Path(package_dir).resolve(), Path(root).resolve()
    current = package_dir
    best = package_dir
    while True:
        if (current / 'pnpm-workspace.yaml').is_file() or read_json(current / 'package.json').get('workspaces'):
            best = current
        elif current != package_dir and any((current / lock).is_file() for lock in LOCKFILES):
            best = current
        if current == root or current.parent == current:
            break
        current = current.parent
    return best


def package_manager_spec(install_dir, detected):
    """(manager, version) honouring package.json `packageManager` (corepack) over lockfile guessing."""
    declared = read_json(Path(install_dir) / 'package.json').get('packageManager')
    if isinstance(declared, str):
        match = re.match(r'(npm|pnpm|yarn|bun)@(\d+)', declared)
        if match:
            return match.group(1), int(match.group(2))
    return detected, None


def yarn_berry(install_dir, version=None):
    return (version or 0) >= 2 or (Path(install_dir) / '.yarnrc.yml').is_file()


class NpmPackageManager:
    """npm: `npm ci` when a lockfile or shrinkwrap pins the tree, else `npm install`."""

    name = 'npm'

    def install_command(self, install_dir, version=None):
        if (install_dir / 'package-lock.json').exists() or (install_dir / 'npm-shrinkwrap.json').exists():
            return ['npm', 'ci', '--no-audit', '--no-fund']
        return ['npm', 'install', '--no-audit', '--no-fund']


class PnpmPackageManager:
    """pnpm: `--frozen-lockfile` when pnpm-lock.yaml exists."""

    name = 'pnpm'

    def install_command(self, install_dir, version=None):
        return ['pnpm', 'install', '--frozen-lockfile'] if (install_dir / 'pnpm-lock.yaml').exists() else ['pnpm', 'install']


class YarnPackageManager:
    """yarn: berry (v2+ or .yarnrc.yml) installs with `--immutable`, classic with `--frozen-lockfile`."""

    name = 'yarn'

    def install_command(self, install_dir, version=None):
        if yarn_berry(install_dir, version):
            return ['yarn', 'install', '--immutable']
        return ['yarn', 'install', '--frozen-lockfile'] if (install_dir / 'yarn.lock').exists() else ['yarn', 'install']


class BunPackageManager:
    """bun: `--frozen-lockfile` when bun.lockb / bun.lock exists."""

    name = 'bun'

    def install_command(self, install_dir, version=None):
        return ['bun', 'install', '--frozen-lockfile'] if any((install_dir / l).exists() for l in ('bun.lockb', 'bun.lock')) else ['bun', 'install']


class PackageManagerFactory:
    """Package manager name -> the class that knows its install command (one place to add a manager)."""

    PACKAGE_MANAGERS = {'npm': NpmPackageManager, 'pnpm': PnpmPackageManager, 'yarn': YarnPackageManager,
                        'bun': BunPackageManager}

    @classmethod
    def create(cls, name):
        """The package manager called `name`, or None when it is not one we can install with."""
        package_manager_class = cls.PACKAGE_MANAGERS.get(name)
        return package_manager_class() if package_manager_class else None


def install_command(manager, install_dir, version=None):
    install_dir = Path(install_dir)
    package_manager = PackageManagerFactory.create(manager)
    return package_manager.install_command(install_dir, version) if package_manager else None


def node_requirements(package_dir, install_dir):
    """.nvmrc / .node-version / engines.node: recorded so a mismatch explains a failed build."""
    found = {}
    for directory in dict.fromkeys([Path(package_dir), Path(install_dir)]):
        for name in ('.nvmrc', '.node-version'):
            path = directory / name
            if path.is_file() and 'nvmrc' not in found:
                found['nvmrc'] = path.read_text(errors='ignore').strip()[:40]
        engines = read_json(directory / 'package.json').get('engines')
        if isinstance(engines, dict) and engines.get('node') and 'engines' not in found:
            found['engines'] = str(engines['node'])[:40]
    return found
