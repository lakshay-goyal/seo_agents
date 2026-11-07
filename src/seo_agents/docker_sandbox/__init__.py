"""Docker sandbox: run the whole SEO pipeline in a fresh Docker container (host side) and drive it from inside.

Files, in reading order (host first, then what runs inside the container):
    command_runners/                  CommandRunner interface, DockerContainerCommandRunner (host -> container),
                                      LocalShellCommandRunner (inside the container), CommandRunnerFactory
    container_runtime_provisioner.py  pip dependencies, build user and optional render tools inside the container
    host_side_sandbox_runner.py       HostSideSandboxRunner: provision, sync sources, run `analyze` (no token) then
                                      `publish` (token only)
    container_phase_entrypoint.py     the driver INSIDE the container: one handler per phase (analyze / publish / all)
    git_repository_cloner.py          GitRepositoryCloner: pipeline step 1, fresh shallow clone
    repository_dependency_installer.py  RepositoryDependencyInstaller: pipeline step 2, install the repo's dependencies

The pull request itself is opened by seo_agents/report_publishing; GitHub URL checks live in
seo_agents/shared/precondition_verifiers/github_verifier.py.
"""
