"""ObservabilitySettings: every environment variable that controls the run log, read in one place.

    SEO_OBSERVABILITY            '0' turns the structured run log off completely (default on)
    SEO_RUN_ID                   id of this run; the host sets it so the container phases share one id
                                 (default: generated, '<UTC time>-<8 hex>')
    SEO_RUN_LOG_DIR              folder that holds one sub-folder per run (default <system temp dir>/seo_agent_runs)
    SEO_RUN_LOG_CONSOLE          '0' stops the extra NODE / TOOL / MODEL terminal lines (default on)
    SEO_RUN_LOG_PROMPTS          '0' keeps model prompts and completions out of the log (default on: the LLM judge
                                 reads them; everything stays on this machine)
    SEO_RUN_LOG_PAYLOAD_CHARS    longest text kept per logged value (default 2000)
    SEO_RUN_LOG_TOOL_CALL_LIMIT  detailed events per tool method per run; later calls are only counted (default 25)

Langfuse (external_service_clients/langfuse_tracing/langfuse_settings.py) has its own LANGFUSE_* variables.
"""

from dataclasses import dataclass
import os
from pathlib import Path
import tempfile

from seo_agents.shared.observability.agent_run_log_sinks import RUN_LOG_FILE_NAME
from seo_agents.shared.observability.agent_run_logger import new_run_id

DEFAULT_PAYLOAD_CHARS = 2000
DEFAULT_TOOL_CALL_LIMIT = 25
OFF_VALUES = {'0', 'false', 'no', 'off'}


def switched_on(value, default=True):
    """True unless the variable is set to 0 / false / no / off (any case); `default` when unset or empty."""
    if value is None or value.strip() == '':
        return default
    return value.strip().lower() not in OFF_VALUES


def positive_int_or_default(value, default):
    """int(value) when it is a whole number >= 1, else `default` (a bad setting must not stop the run)."""
    try:
        number = int(value)
    except (TypeError, ValueError):
        return default
    return number if number >= 1 else default


@dataclass(frozen=True)
class ObservabilitySettings:
    enabled: bool
    run_id: str
    run_log_root: Path           # holds one folder per run
    console: bool
    log_prompts: bool
    payload_chars: int
    tool_call_limit: int

    @property
    def run_dir(self):
        """<run_log_root>/<run_id>: the folder of this run (run log, evaluation report)."""
        return self.run_log_root / self.run_id

    @property
    def run_log_path(self):
        return self.run_dir / RUN_LOG_FILE_NAME

    @classmethod
    def from_environment(cls, environment=None):
        env = os.environ if environment is None else environment
        return cls(
            enabled=switched_on(env.get('SEO_OBSERVABILITY')),
            run_id=(env.get('SEO_RUN_ID') or '').strip() or new_run_id(),
            run_log_root=Path((env.get('SEO_RUN_LOG_DIR') or '').strip() or Path(tempfile.gettempdir()) / 'seo_agent_runs'),
            console=switched_on(env.get('SEO_RUN_LOG_CONSOLE')),
            log_prompts=switched_on(env.get('SEO_RUN_LOG_PROMPTS')),
            payload_chars=positive_int_or_default(env.get('SEO_RUN_LOG_PAYLOAD_CHARS'), DEFAULT_PAYLOAD_CHARS),
            tool_call_limit=positive_int_or_default(env.get('SEO_RUN_LOG_TOOL_CALL_LIMIT'), DEFAULT_TOOL_CALL_LIMIT))
