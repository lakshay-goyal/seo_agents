"""WorkflowNodeCompletionEvaluator: did every LangGraph node of every stage finish without an error?

One level below the pipeline steps: a step can finish 'ok' although a node inside it failed and was caught. Three
kinds of problem:

    failed node         a workflow_node span finished with status error
    unfinished node     a workflow_node span started and never finished
    silent stage        a stage that runs a workflow (explore, keywords, onpage, offpage) finished ok and logged
                        NO workflow node, while other stages did log nodes. Either the stage returned before its
                        graph ran (short-circuited), or its nodes are not wrapped with logged_workflow_node
                        (an instrumentation gap). Both mean this run cannot vouch for that stage.

Score: nodes that finished ok / (all nodes + silent stages).
"""

from collections import Counter

from seo_agents.agent_evaluation.agent_run_record.agent_run_record import SPAN_UNFINISHED
from seo_agents.agent_evaluation.evaluation_domain_models import EvaluationCategory
from seo_agents.agent_evaluation.evaluation_framework.base_evaluator import BaseEvaluator
from seo_agents.agent_evaluation.trajectory_evaluators.evaluator_helpers import (agent_spans, counted, span_reference)
from seo_agents.shared.observability.agent_run_event import STATUS_ERROR, STATUS_OK, SpanKind

STAGES_THAT_RUN_A_WORKFLOW = ('explore', 'keywords', 'onpage', 'offpage')


class WorkflowNodeCompletionEvaluator(BaseEvaluator):
    name = 'workflow_node_completion'
    category = EvaluationCategory.TRAJECTORY
    description = ('Every workflow node finished without an error, and every stage that ran a workflow logged its '
                   'nodes.')

    def not_applicable_reason(self, run):
        return None if agent_spans(run, SpanKind.WORKFLOW_NODE) else 'the run log has no workflow node spans'

    def evaluate(self, run):
        nodes = agent_spans(run, SpanKind.WORKFLOW_NODE)
        failed = [node for node in nodes if node.status == STATUS_ERROR]
        unfinished = [node for node in nodes if node.status == SPAN_UNFINISHED]
        silent_stages = self.silent_stages(run, nodes)
        problems = len(failed) + len(unfinished) + len(silent_stages)
        details = {'nodes': len(nodes), 'failed_nodes': len(failed), 'unfinished_nodes': len(unfinished),
                   'silent_stages': silent_stages,
                   'problem_nodes_by_stage': dict(Counter(str(node.stage) for node in failed + unfinished))}
        if not problems:
            return self.passed(counted(len(nodes), 'workflow node') + ', all finished without an error',
                               details=details)
        findings = ([self.finding('node ' + node.name + ' failed', evidence=span_reference(node)) for node in failed]
                    + [self.finding('node ' + node.name + ' never finished', evidence=span_reference(node))
                       for node in unfinished]
                    + [self.finding('stage ' + stage + ' finished ok and logged no workflow node',
                                    evidence={'stage': stage}) for stage in silent_stages])
        summary = ', '.join(part for part in (
            counted(len(failed), 'failed node') if failed else '',
            counted(len(unfinished), 'unfinished node') if unfinished else '',
            counted(len(silent_stages), 'stage') + ' without nodes (' + ', '.join(silent_stages) + ')'
            if silent_stages else '') if part) + ' of ' + counted(len(nodes), 'workflow node')
        return self.failed(summary, score=(len(nodes) - len(failed) - len(unfinished)) / (len(nodes) + len(silent_stages)),
                           findings=findings, suggestions=self.suggestions(failed, unfinished, silent_stages),
                           details=details)

    @staticmethod
    def silent_stages(run, nodes):
        stages_with_nodes = {node.stage for node in nodes}
        return [stage for stage in STAGES_THAT_RUN_A_WORKFLOW
                if stage not in stages_with_nodes and (step := run.pipeline_step(stage)) is not None
                and step.status == STATUS_OK]

    @staticmethod
    def suggestions(failed, unfinished, silent_stages):
        suggestions = []
        if failed:
            suggestions.append('Start with node ' + failed[0].name + ': its `error` and the failed tool or model calls '
                               'inside it (same parent span) show what went wrong.')
        if unfinished:
            suggestions.append('Node ' + unfinished[0].name + ' never finished: the process stopped inside it; give '
                               'its slow calls a timeout so the node fails with an error instead.')
        if silent_stages:
            suggestions.append('Stage ' + silent_stages[0] + ' logged no node: check that its workflow adds nodes '
                               'with logged_workflow_node(...) and that the stage did not return before invoking '
                               'its graph.')
        return suggestions
