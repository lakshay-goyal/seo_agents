# Separation of concerns: verification, errors, implementation

> Historical document: written before the pipeline-aligned layout of [ADR 0004](../decisions/0004-pipeline-aligned-layout.md). Old paths map to new ones in [learning-layout-rename-map.md](learning-layout-rename-map.md).

Date: 2026-11-06. Status: **COMPLETE**. Goal: implementation functions verify first, then execute. Precondition
checks live in `verification/`, and shared exception types, exit codes and repeated error handling in `errors/`.
Behaviour is unchanged (see "Evidence").

## Layers

| Package | Responsibility | May import |
| --- | --- | --- |
| `errors/exceptions.py` | `ConfigurationError`, `InvalidInputError`, `PreconditionError`, `CommandFailedError`. Each subclasses the built-in it replaces (`RuntimeError` / `ValueError`) | - |
| `errors/error_codes.py` | `EXIT_OK` 0, `EXIT_FAILURE` 1 (`SystemExit(message)`), `EXIT_INVALID_INPUT` 2 | - |
| `errors/error_handler.py` | `describe_error`, `labelled_error`, `log_failure`, `attempt`, `require_success`, `exit_on_error`, `reject_input`, `close_quietly` | `runtime` |
| `verification/github_verifier.py` | `GitHubVerifier`: repository URL, base SHA, branch name, `gh` login, push branch | `errors` |
| `verification/environment_verifier.py` | `EnvironmentVerifier`: required variables, provider credentials, `positive_int` / `bounded_int` settings, `forbid_flag`, model tier and reasoning-effort policy, `--env-file` entries | `errors` |
| `verification/input_verifier.py` | `InputVerifier`: container request and bundle, PR reports shape, `seo_reports` site model, exploration category and snapshot, repository-relative paths | `errors` |

Both packages sit below every other package. `tests/test_import_boundaries.py` enforces that, and
`tests/test_layer_responsibilities.py` enforces three rules:
- an `if <env read>: raise` check exists only in `verification/`;
- `'<Type>: <message>'` text is built only in `errors/`;
- a best-effort `close()` uses `close_quietly`.

When a verifier method raises on a path whose errors are recorded as text (`describe_error` prints the type name),
it takes `error=` so the caller keeps the type it raised before.

## Audit method

An AST scan of all 181 modules (2029 functions) under `src/seo_agents` looked for:
- environment reads followed by `raise`;
- `if` checks that only raise;
- inline `type(e).__name__` formatting;
- broad `except` blocks that only `pass`;
- `try/finally` resource handling.

Each hit was classified as verification, error handling, business decision or resource lifecycle.

## Extracted (module -> where the responsibility went)

| Module | Before | Now |
| --- | --- | --- |
| `main.py` | URL check, `GITHUB_TOKEN` check, overrides, sandbox lifecycle and logging in one `main` | `main`: parse -> `GitHubVerifier.is_valid` / `reject_input` (exit 2) -> `EnvironmentVerifier.github_token` -> `run_in_sandbox` (always closes) -> `EXIT_OK`; helpers `repository_url`, `stage_overrides` |
| `sandbox/container_entrypoint.py` | argv parsing and `SystemExit` checks inline; unused `ContainerEntrypoint` wrapper | `ContainerRequest.from_argv` -> `InputVerifier.verify_container_request` (`verify_bundle_argument` after `START`, as before) -> run; bundle check -> `verify_bundle`; wrapper deleted |
| `sandbox/host_pipeline.py` | four inline result/marker checks | `require_success`, `run_phase` (one helper for both phases) |
| `sandbox/runners/docker_sandbox.py` | env-file entry check inside the temp-file `try`; inline container-start and tool-install result checks; inline best-effort env-file unlink | `EnvironmentVerifier.verify_env_file_entries` before the file is created; `require_success` (with `hint`) for start and install; tool install split into `ensure_git_tools`, and `create_sandbox` closes the sandbox when it fails; `close_quietly(..., ignore=OSError)` for the unlink |
| `sandbox/git/repository_clone.py` | URL check, result check, SHA regex | `GitHubVerifier.verify_repository_url`, `require_success`, `is_commit_sha` |
| `sandbox/git/pull_request.py` | URL, token, SHA, branch, login, path and reports-shape checks, `run_or_fail` result check; a 60-line `create_pr` doing checkout, fork, branch, commit, push and PR | `GitHubVerifier`, `EnvironmentVerifier.github_token`, `InputVerifier.verify_relative_path` / `verify_reports`, `require_success`; report contracts stay (`validate_report`); `create_pr` now runs five named steps: `ensure_checkout`, `fork_and_base`, `commit_files`, `push_branch`, `open_or_reuse_pr` (same commands, same order) |
| `sandbox/github_url_validation.py` | URL regex + `GitHubUrlValidator` | deleted; moved into `verification/github_verifier.py` (`GitHubVerifier`; `sandbox` still exports `is_valid_github_url`; the unused `GitHubUrlValidator` name is gone) |
| `onpage/__main__.py`, `keyword_research/__main__.py` | duplicated `.env` loading and blank-variable cleanup, key check, `try/except -> SystemExit` | `config.env_settings.load_env_files` / `drop_blank_env`, `EnvironmentVerifier.require`, `exit_on_error` |
| `onpage/output/pr_publisher.py` | protected-branch check | `GitHubVerifier.verify_push_branch` |
| `keyword_research/keyword_research.py` | `attempt`, key check, eight inline error strings | `errors.attempt`, `EnvironmentVerifier.require(..., error=KeywordResearchConfigError)`, `describe_error` / `labelled_error`; `KeywordResearchConfigError` now subclasses `ConfigurationError` |
| `orchestrator.py` | `failure()` formatted and logged inline | `log_failure` |
| `infrastructure/llm/chat_model_factory.py` | key check, `OPENROUTER_MAX_TOKENS` parsing and range check | `EnvironmentVerifier.require(..., error=RuntimeError)`, `positive_int` |
| `infrastructure/llm/model_tiers.py` | large-tier gate, reasoning-effort check | `verify_model_tier`, `verify_reasoning_effort` |
| `infrastructure/seo_providers/{dataforseo,google_ads,search_console}.py` | three copies of "credentials not configured"; DataForSEO spend-cap check | `EnvironmentVerifier.require_credentials`, `verify_spend_cap` |
| `site_reports/exploration_reports.py` | missing `index.json` check | `InputVerifier.verify_site_model_dir` (still `FileNotFoundError`) |
| `repo_analysis/.../category_extractor_agent.py` | category, `SEO_NO_LLM`, three bounded settings and empty-snapshot checks | `verify_choice`, `forbid_flag`, `bounded_int` (moved from `config/env_settings.py`), `verify_source_captured` |
| `repo_analysis/measurement/{link_checker,page_renderer}.py` | three `try: x.close() except Exception: pass` | `close_quietly` |
| about 30 sites in `onpage`, `keyword_research`, `repo_analysis`, `infrastructure` | inline `type(e).__name__ + ': ' + str(e)[:N]` | `describe_error(e, N)` / `labelled_error(label, e, N)` |

## Classified and kept in place

| Kind | Where | Why |
| --- | --- | --- |
| Domain validation | LLM answer validators (`onpage/checks/*.validate`, `onpage/validation/`, gap workers), report contracts (`repo_analysis/.../report_contracts.py`, `observation_verification.py`), keyword gates (`keyword_research/judge/`) | business rules of their feature; the task keeps domain decisions in place |
| Adapter protocol errors | `http_cache.fetch` (HTTP / JSON / network -> `ProviderError`), DataForSEO response and spend-cap checks, `questions` disabled switch, `call_errors.classify_error`, `jev_client` | translating a service's responses into the adapter's own error type is that adapter's job; `ProviderError` is recorded per provider by `attempt` |
| Business fallbacks with `except: pass` | `site_reports/head_recipes.py` (two shared-recipe fallbacks), `content_writer.skill_ladder`, `html_extractor.extract`, `site_server.wait_for` polling | these are pre-existing decisions, not lost errors. Each one has a `noqa` reason in place and continues with a defined value: the local recipe table, the local tier ladder, the text parsed so far, or the next poll attempt. Logging or narrowing the exception would change run output or let new exceptions escape, against "preserve behaviour". New code may not add this pattern for cleanup (see the guard test) |
| Type-name-only fields | e.g. `'error': type(error).__name__` in probes and measurement, `actual_type` in observation hints | data fields, not `'<Type>: <message>'` text |
| Reads with no check | `int(os.environ.get('SEO_PR_COMMIT_BUDGET', ...))`, `skill_writer` attempts, `env_number` / `env_flag` readers | they have no check to move; adding one would change behaviour |
| Stdlib-only module | `sandboxed_script/script_worker.py` | runs as `python -I -B` and must not import the package (exempted in the guard test) |
| Tool classes | `SandboxPipeline`, `RepositoryCloner`, `PullRequestPublisher`, `OnpagePrPublisher` | the repository's class-per-tool convention (52 classes with a "Tool: ..." docstring; ADR 0001 keeps class names unchanged): `main.py`, `orchestrator.py` step 1, `report_bundle.py` and the entrypoint call them, the architecture docs name them, and `config/tool_mapping.py` registers `OnpagePrPublisher`. They are the public tool interface, not verification or error handling. The unused `ContainerEntrypoint` class and `GitHubUrlValidator` alias were removed |

## Owner decisions (2026-11-06)

The task's constraints conflict on two items, and the repository owner decided both:

- **Tool wrapper classes** (`SandboxPipeline`, `RepositoryCloner`, `PullRequestPublisher`, `OnpagePrPublisher`):
  **keep**. "Avoid unnecessary wrappers" conflicts with "follow existing conventions" and "preserve APIs".
- **The five `except Exception: pass` fallbacks**: **leave as-is**. "Never silently swallow" conflicts with "preserve
  behaviour and outputs". Logging them would add run-log lines; narrowing them would let new exceptions stop a run.

## Per function: what each operational function does now

Each function below has one job; verification and error handling are calls into `verification/` / `errors/`.

| Function | Responsibility |
| --- | --- |
| `main.parse_args` / `repository_url` / `stage_overrides` | parse the CLI / choose the repository (default with notice) / CLI flags -> env overrides |
| `main.forward_env` | allowlisted environment for the container |
| `main.run_in_sandbox` | sandbox lifecycle: create, run, always close |
| `main.main` | verify (URL -> exit 2, token) then run and log the result |
| `orchestrator.<step>` (6) | one pipeline step each; steps 4-5 record failures with `log_failure` |
| `orchestrator.build_graph` / `run_pipeline` / `logged` | wire the graph / run it / time a step |
| `container_entrypoint.ContainerRequest.from_argv` | argv -> request |
| `container_entrypoint.main` | verify request, run the phase, print markers |
| `container_entrypoint.analyze` / `publish` | run the pipeline / verify bundle and open the PR |
| `host_pipeline.ensure_container_runtime` / `ensure_render_runtime` / `sync_sources` | provision Python deps / best-effort render runtime / copy sources |
| `host_pipeline.phase_envs` / `marker` / `run_phase` / `run_pipeline_in_sandbox` | split the token between phases / parse a marker / run one phase and require its marker / analyze then publish |
| `docker_sandbox.write_env_file` | verify entries, write the 0600 env file (cleanup on failure) |
| `docker_sandbox.DockerSandbox.*`, `run_docker`, `limit_flags`, `run_command` | one docker operation each |
| `docker_sandbox.create_sandbox` / `ensure_git_tools` | boot (or reuse) the container; close it if provisioning fails / install git and gh when missing |
| `repository_clone.owner_repo` / `repo_folder` / `clone_command` / `head_sha` / `clone_repo` | parse / path / command / analysed SHA / verify URL then clone |
| `pull_request.prepare_pr` | verify inputs and build the PR plan (no side effects) |
| `pull_request.ensure_checkout` / `fork_and_base` / `commit_files` / `push_branch` / `open_or_reuse_pr` | one git/gh stage each |
| `pull_request.create_pr` | run the stages in order |
| `pull_request.commit_plan` / `summary_markdown` / `scrub_paths` / `run_branch` | budget the committed files / PR summary / strip local paths / default branch name |
| `pull_request.check_reports` / `split_github_url` / `login_env` / `run_or_fail` / `safe_relative` | report contracts / URL -> owner, repo, folder / token env / run one command / path check (delegates to verifiers) |
| `onpage.__main__.main`, `keyword_research.__main__.main` | prepare env, verify (or `exit_on_error`), run the workflow, log the output |
| `onpage.output.pr_publisher.publish` | verify the branch, commit and push `seo_reports/onpage/` |
| `config.env_settings.env_flag` / `load_env_files` / `drop_blank_env` | typed reader / load .env / clear empty overrides |
| `chat_model_factory.ChatModelFactory.create` | verify key and token cap, build the client |
| `model_tiers.model_for_tier` / `reasoning_effort_for` | resolve the model / resolve the effort (policy checks via the verifier) |
| provider `post` / `_post` / `query` | verify credentials, call the API, translate its errors |
| `exploration_reports.load_reports` | verify the site model exists, load it |
| `category_extractor_agent.run_exploration_agent` (prologue) | verify category, model switch, limits and snapshot, then run the extractor loop |

Independent confirmation: a reviewer agent checked every row of this table against the code and answered YES or NO
per row. It marked 25 of 28 YES. The three NOs were the `DockerSandbox.run` env-file unlink, the inline result
checks in `create_sandbox`, and the DataForSEO spend cap; all three are fixed as listed above.

## Evidence

- A characterization script covers 79 verification, error and execution paths (including every git/gh command of a
  full `create_pr` run, for a new PR, an existing PR and a same-owner fork) across the CLIs, sandbox, clone, PR, docker,
  stage CLIs, providers, LLM settings, legacy extractor, site reports and orchestrator. It records return values,
  exception built-in types, messages, `SystemExit` codes and log lines. Its output from a clean `HEAD` worktree and
  from the working tree is identical.
- Real process exit codes: `seo-agents https://gitlab.com/a/b` gives 2; `container_entrypoint.py` with no args or a
  malformed URL gives 1, with the same stderr text.
- Tests: all pass, including `tests/test_verification_and_errors.py` (verifiers, handlers, CLI exit codes) and
  `tests/test_layer_responsibilities.py`.

## Accepted differences

- An uncaught error's traceback names the new subclass (for example `ConfigurationError` instead of `RuntimeError`).
  The message, exit code and `except RuntimeError` / `except ValueError` behaviour are unchanged.
- `write_env_file` verifies entries before it creates the temp file, so a rejected entry no longer creates and
  deletes one.
