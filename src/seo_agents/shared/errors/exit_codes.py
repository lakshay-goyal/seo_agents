"""Process exit codes of the CLIs (`seo-agents`, `python -m seo_agents.<stage>`, docker_sandbox/container_phase_entrypoint.py)."""

EXIT_OK = 0
EXIT_FAILURE = 1        # `raise SystemExit(message)`: Python prints the message to stderr and exits with 1
EXIT_INVALID_INPUT = 2  # `seo-agents <url>`: the URL is not a plain https://github.com/<owner>/<repo> link
