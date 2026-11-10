"""LangfuseScorePublisher: attach the evaluation scores of a run to its Langfuse trace.

    is_configured()           True when the Langfuse keys are set (and SEO_LANGFUSE is not '0')
    publish(run_id, scores)   send every score; returns how many were handed to Langfuse. Never raises.
    trace_url(run_id)         the page of the run's trace in the Langfuse UI, or None

A score is a dict:

    {'name': 'pipeline_step_completion',       required
     'value': 0.75,                            required: a number (0..1), a bool, or text for a CATEGORICAL score
     'data_type': 'NUMERIC',                   'NUMERIC' | 'CATEGORICAL' | 'BOOLEAN'; guessed from the value if absent
     'comment': 'bundle step missing',         optional: shown next to the score
     'metadata': {'category': 'trajectory'}}   optional

The trace is found through the run id alone: its id is Langfuse.create_trace_id(seed=run_id), the same id
LangfuseTraceSink wrote the trace under. So scores can be published from the run itself or later, from another
process that only has the run folder.

Each score gets a STABLE id made from the run id and the score name. Publishing the scores of the same run twice
(evaluating a run folder again) therefore replaces the earlier values instead of adding a second set.
"""

import hashlib

from seo_agents.external_service_clients.langfuse_tracing.langfuse_client_factory import LangfuseClientFactory
from seo_agents.external_service_clients.langfuse_tracing.langfuse_settings import LangfuseSettings
from seo_agents.shared.errors.error_reporting import describe_error
from seo_agents.shared.workflow_support.step_logger import write_line

NUMERIC, CATEGORICAL, BOOLEAN = 'NUMERIC', 'CATEGORICAL', 'BOOLEAN'
SCORE_DATA_TYPES = (NUMERIC, CATEGORICAL, BOOLEAN)
ERROR_TEXT_LIMIT = 200


def stable_score_id(run_id, score_name):
    """The same 32 hex characters for the same run and score name, so re-publishing overwrites."""
    return hashlib.sha256((str(run_id) + ':score:' + str(score_name)).encode('utf-8')).hexdigest()[:32]


def data_type_of(score):
    """The score's declared data type, else the one its value implies (text -> CATEGORICAL, bool -> BOOLEAN)."""
    declared = str(score.get('data_type') or '').upper()
    if declared in SCORE_DATA_TYPES:
        return declared
    value = score.get('value')
    if isinstance(value, str):
        return CATEGORICAL
    return BOOLEAN if isinstance(value, bool) else NUMERIC


def score_value_for_langfuse(value, data_type):
    """Langfuse wants text for a CATEGORICAL score and a number for the others (a BOOLEAN is 1.0 or 0.0)."""
    return str(value) if data_type == CATEGORICAL else float(value)


class LangfuseScorePublisher:
    """Publishes evaluation scores to the Langfuse trace of a run."""

    def __init__(self, settings=None, client_factory=None):
        self.settings = settings or LangfuseSettings.from_environment()
        self.client_factory = client_factory or LangfuseClientFactory(self.settings)
        self.warned = False

    def is_configured(self):
        return self.settings.is_configured

    def publish(self, run_id, scores):
        """Send `scores` (see the module docstring) for run `run_id`; returns how many were handed to Langfuse."""
        client = self.reachable_client()
        if client is None:
            return 0
        sent = 0
        try:
            trace_id = client.create_trace_id(seed=str(run_id))
            for score in scores:
                sent += 1 if self.publish_one(client, run_id, trace_id, score) else 0
            client.flush()
        except Exception as error:  # noqa: BLE001 - scores in Langfuse are an extra; the evaluation report is on disk
            self.warn_once(error)
        return sent

    def publish_one(self, client, run_id, trace_id, score):
        """Hand one score to the SDK; False (after the first warning) when the score is unusable."""
        try:
            data_type = data_type_of(score)
            client.create_score(
                trace_id=trace_id, name=str(score['name']), value=score_value_for_langfuse(score['value'], data_type),
                data_type=data_type, comment=score.get('comment'), metadata=score.get('metadata'),
                score_id=stable_score_id(run_id, score['name']))
            return True
        except Exception as error:  # noqa: BLE001 - one bad score must not lose the others
            self.warn_once(error)
            return False

    def trace_url(self, run_id):
        """The Langfuse UI page of the run's trace, or None (not configured, unreachable, or the lookup failed).
        The SDK asks the server for the project id the first time, so this is a network call."""
        client = self.reachable_client()
        if client is None:
            return None
        try:
            return client.get_trace_url(trace_id=client.create_trace_id(seed=str(run_id)))
        except Exception as error:  # noqa: BLE001 - the link is a convenience
            self.warn_once(error)
            return None

    def reachable_client(self):
        try:
            return self.client_factory.create_reachable()
        except Exception as error:  # noqa: BLE001 - never let Langfuse stop an evaluation
            self.warn_once(error)
            return None

    def warn_once(self, error):
        if self.warned:
            return
        self.warned = True
        write_line('WARNING: Langfuse scores: ' + describe_error(error, ERROR_TEXT_LIMIT)
                   + ' (the evaluation report on disk is unaffected; further Langfuse errors are not shown).')
