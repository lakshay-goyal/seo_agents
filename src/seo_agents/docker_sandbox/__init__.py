"""Docker sandbox: run the whole SEO pipeline in a fresh Docker container (host side) and drive it from inside.

Files, in reading order (host first, then what runs inside the container):
    command_runners/                  CommandRunner interface, DockerContainerCommandRunner (host -> container),
                                      LocalShellCommandRunner (inside the container), CommandRunnerFactory
    container_runtime_provisioner.py  pip dependencies, build user and optional render tools inside the container
    container_host_access.py          how the container reaches a service on the host (Langfuse): host.docker.internal
    host_side_sandbox_runner.py       HostSideSandboxRunner: provision, sync sources, run `analyze` (no token) then
                                      `publish` (token only), then copy the agent run folder to the host
    container_run_folder_collector.py ContainerRunFolderCollector: the run log folder, container -> host (hostile-input
                                      safe: regular files only, size cap, never outside the destination)
    container_phase_entrypoint.py     the driver INSIDE the container: one handler per phase (analyze / publish / all),
                                      each inside one observed run (agent_observability)
    git_repository_cloner.py          GitRepositoryCloner: pipeline step 1, fresh shallow clone
    repository_dependency_installer.py  RepositoryDependencyInstaller: pipeline step 2, install the repo's dependencies

The pull request itself is opened by seo_agents/report_publishing; GitHub URL checks live in
seo_agents/shared/precondition_verifiers/github_verifier.py.
"""
