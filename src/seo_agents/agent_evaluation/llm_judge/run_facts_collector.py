"""RunFactsCollector: the numbers of one run, as a small dict a judge can read before the timeline.

A judge reasons better about "was this efficient?" when it is GIVEN the totals instead of having to add them up from
the timeline (models are poor at counting lines). These facts are plain arithmetic over the run log, computed by code:

    {'run_id', 'run_name', 'phase',
     'wall_clock_seconds',
     'pipeline_steps': [{'name', 'status', 'duration_seconds', 'error'}],     in run order
     'pipeline_steps_never_started': ['offpage'],
     'counts': {'workflow_nodes', 'tool_calls', 'failed_tool_calls', 'model_calls', 'failed_model_calls',
                'rejected_model_answers', 'provider_errors', 'unfinished_spans'},
     'model_usage': {'input_tokens', 'output_tokens', 'cached_input_tokens', 'cost_usd',
                     'calls_by_label': {'onpage:page-plan': 12, ...}},
     'pipeline_errors': ['keywords: TimeoutError: ...']}

The evaluation's own activity (step 'evaluate', the judge's 'evals:' model calls) is never counted.

    RunFactsCollector().collect(run) -> dict
"""

from seo_agents.agent_evaluation.llm_judge.graded_run_activity import EVALUATION_STAGE, GradedRunActivity
from seo_agents.shared.observability.agent_run_event import PIPELINE_STEP_NAMES, PointKind, SpanKind

ERROR_TEXT_CHARS = 200
LABEL_ROWS = 30          # most-used model labels listed


class RunFactsCollector:
    """Computes the facts of an AgentRunRecord."""

    def collect(self, run):
        activity = GradedRunActivity(run)
        run_span = next(iter(activity.spans(kind=SpanKind.RUN)), None)
        return {'run_id': run.run_id,
                'run_name': run_span.name if run_span else None,
                'phase': run_span.attribute('phase') if run_span else None,
                'wall_clock_seconds': activity.wall_clock_seconds(),
                'pipeline_steps': self.pipeline_steps(activity),
                'pipeline_steps_never_started': self.steps_never_started(activity),
                'counts': self.counts(activity),
                'model_usage': self.model_usage(activity),
                'pipeline_errors': [error[:ERROR_TEXT_CHARS] for error in run.pipeline_errors]}

    @staticmethod
    def pipeline_steps(activity):
        return [{'name': step.name, 'status': step.status, 'duration_seconds': step.duration_seconds,
                 'error': step.error[:ERROR_TEXT_CHARS] if step.error else None}
                for step in activity.spans(kind=SpanKind.PIPELINE_STEP)]

    @staticmethod
    def steps_never_started(activity):
        """The agent's steps (everything but 'evaluate') that have no span. Only meaningful for a pipeline run: a
        single-stage command line run has no pipeline steps at all, and then nothing is reported as missing."""
        started = {step.name for step in activity.spans(kind=SpanKind.PIPELINE_STEP)}
        if not started:
            return []
        return [name for name in PIPELINE_STEP_NAMES if name != EVALUATION_STAGE and name not in started]

    @staticmethod
    def counts(activity):
        tool_calls = activity.spans(kind=SpanKind.TOOL_CALL)
        model_calls = activity.spans(kind=SpanKind.MODEL_CALL)
        unfinished = [span for span in activity.spans() if not span.finished and span.kind != SpanKind.RUN]
        return {'workflow_nodes': len(activity.spans(kind=SpanKind.WORKFLOW_NODE)),
                'tool_calls': len(tool_calls),
                'failed_tool_calls': sum(1 for call in tool_calls if call.failed),
                'model_calls': len(model_calls),
                'failed_model_calls': sum(1 for call in model_calls if call.failed),
                'rejected_model_answers': len(activity.point_events(kind=PointKind.VALIDATION_REJECTED)),
                'provider_errors': len(activity.point_events(kind=PointKind.PROVIDER_ERROR)),
                'unfinished_spans': len(unfinished)}

    @staticmethod
    def model_usage(activity):
        """Token and cost totals of the agent's model calls (cost_usd is None when no call reported a cost)."""
        usage = {'input_tokens': 0, 'output_tokens': 0, 'cached_input_tokens': 0, 'cost_usd': None, 'calls_by_label': {}}
        for call in activity.spans(kind=SpanKind.MODEL_CALL):
            for key in ('input_tokens', 'output_tokens', 'cached_input_tokens'):
                usage[key] += int(call.attribute(key) or 0)
            cost = call.attribute('cost_usd')
            if isinstance(cost, (int, float)):
                usage['cost_usd'] = round((usage['cost_usd'] or 0.0) + cost, 6)
            usage['calls_by_label'][call.name] = usage['calls_by_label'].get(call.name, 0) + 1
        most_used = sorted(usage['calls_by_label'].items(), key=lambda row: (-row[1], row[0]))[:LABEL_ROWS]
        usage['calls_by_label'] = dict(most_used)
        return usage
