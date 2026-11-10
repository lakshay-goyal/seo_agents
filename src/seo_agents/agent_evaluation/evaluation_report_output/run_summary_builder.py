"""RunSummaryBuilder: the plain facts of a run, for the top of the evaluation report.

No judgement here, only numbers a reader wants before reading any verdict (and that the LLM advisor gets as context):

    run_id, wall_clock_seconds
    steps                 [{'name', 'status', 'seconds'}] in the order they started
    counts                events, workflow nodes, tool calls, model calls, log messages
    tool_error_count      tool calls that finished with status error
    model_usage           AgentRunRecord.model_usage(): calls, tokens, cost, per-model table
    pipeline_errors       the errors of optional steps that failed
    unfinished_spans      [{'kind', 'name', 'stage'}] spans that started and never finished
    most_called_tools     top 10 [{'tool_call', 'calls', 'failed_calls'}]
    slowest_spans         top 5 [{'kind', 'name', 'stage', 'seconds'}] among nodes, tool calls, model calls, operations

    RunSummaryBuilder().build(run_record)   -> dict (JSON-ready)
"""

from seo_agents.shared.observability.agent_run_event import PointKind, SpanKind

MOST_CALLED_TOOLS_SHOWN = 10
SLOWEST_SPANS_SHOWN = 5
SPAN_KINDS_RANKED_BY_DURATION = (SpanKind.WORKFLOW_NODE, SpanKind.TOOL_CALL, SpanKind.MODEL_CALL, SpanKind.OPERATION)


class RunSummaryBuilder:
    """`RunSummaryBuilder().build(run_record)` -> the facts of the run as a dict."""

    def build(self, run):
        tool_calls = run.tool_calls()
        return {
            'run_id': run.run_id,
            'wall_clock_seconds': run.wall_clock_seconds(),
            'steps': [{'name': step.name, 'status': step.status, 'seconds': step.duration_seconds}
                      for step in run.pipeline_steps()],
            'counts': {'events': len(run.events), 'workflow_nodes': len(run.workflow_nodes()),
                       'tool_calls': len(tool_calls), 'model_calls': len(run.model_calls()),
                       'log_messages': len(run.point_events(kind=PointKind.MESSAGE))},
            'tool_error_count': sum(1 for call in tool_calls if call.failed),
            'model_usage': run.model_usage(),
            'pipeline_errors': run.pipeline_errors,
            'unfinished_spans': [{'kind': span.kind, 'name': span.name, 'stage': span.stage}
                                 for span in run.unfinished_spans()],
            'most_called_tools': self.most_called_tools(tool_calls),
            'slowest_spans': self.slowest_spans(run),
        }

    @staticmethod
    def most_called_tools(tool_calls):
        rows = {}
        for call in tool_calls:
            row = rows.setdefault(call.name, {'tool_call': call.name, 'calls': 0, 'failed_calls': 0})
            row['calls'] += 1
            row['failed_calls'] += 1 if call.failed else 0
        return sorted(rows.values(), key=lambda row: row['calls'], reverse=True)[:MOST_CALLED_TOOLS_SHOWN]

    @staticmethod
    def slowest_spans(run):
        timed = [span for span in run.all_spans
                 if span.kind in SPAN_KINDS_RANKED_BY_DURATION and isinstance(span.duration_seconds, (int, float))]
        timed.sort(key=lambda span: span.duration_seconds, reverse=True)
        return [{'kind': span.kind, 'name': span.name, 'stage': span.stage, 'seconds': span.duration_seconds}
                for span in timed[:SLOWEST_SPANS_SHOWN]]
