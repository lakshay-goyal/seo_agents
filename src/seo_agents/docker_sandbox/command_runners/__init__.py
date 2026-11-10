"""Command runners: one interface (CommandRunner) for running shell commands, writing and reading files, two places
to run them.

Files, in reading order:
    command_result.py                   CommandResult: stdout, stderr, exit code (+ `success`) of one command
    command_runner.py                   CommandRunner: the abstract interface (run, write, read, close)
    docker_container_command_runner.py  DockerContainerCommandRunner: host -> `docker exec` into the sandbox container,
                                        plus start_docker_container() (boot, limits, git/gh install)
    local_shell_command_runner.py       LocalShellCommandRunner: runs bash directly (used inside the container)
    command_runner_factory.py           CommandRunnerFactory: create('docker' | 'local')
"""
