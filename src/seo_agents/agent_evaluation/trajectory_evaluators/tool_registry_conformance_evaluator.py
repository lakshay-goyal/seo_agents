"""ToolRegistryConformanceEvaluator: did every node use only the tools it is declared to use?

shared/config/agent_tool_registry.py is the written design of the agent: TOOL_CLASSES names every tool and
AGENT_TOOLS says which tools each node is given. The run log says what really happened. Comparing the two finds:

    unknown tool        a tool_call whose `tool` is not a TOOL_CLASSES key
    unknown agent_key   a tool_call made by a node whose agent_key is not an AGENT_TOOLS key
    undeclared tool     the node is known, the tool is known, and AGENT_TOOLS[agent_key] does not list that tool:
                        either the registry is stale, or the node reaches for something it was not given

The agent_key of a call is its own `agent_key` attribute, else the one of the workflow node it ran inside. Two kinds
of call are only checked against TOOL_CLASSES, because AGENT_TOOLS has nothing to say about them:
    - a call with no agent_key at all (made outside any node);
    - a call made by ANOTHER TOOL (its span is inside a tool_call span): AGENT_TOOLS lists the tools a node is
      given, not the tools those tools use internally (content_writer calling chat_model_factory).

Score: conforming calls / all calls. Identical problems are reported once, with how many calls had them.
"""

from collections import Counter

from seo_agents.agent_evaluation.evaluation_domain_models import EvaluationCategory
from seo_agents.agent_evaluation.evaluation_framework.base_evaluator import BaseEvaluator
from seo_agents.agent_evaluation.trajectory_evaluators.evaluator_helpers import agent_spans, counted
from seo_agents.shared.config.agent_tool_registry import AGENT_TOOLS, TOOL_CLASSES
from seo_agents.shared.observability.agent_run_event import SpanKind

UNKNOWN_TOOL = 'unknown tool'
UNKNOWN_AGENT_KEY = 'unknown agent_key'
UNDECLARED_TOOL = 'undeclared tool'

SUGGESTION_BY_PROBLEM = {
    UNKNOWN_TOOL: 'Add the tool to TOOL_CLASSES in shared/config/agent_tool_registry.py (name -> module:Class), or fix '
                  'the name the tool call is logged with.',
    UNKNOWN_AGENT_KEY: 'Add the node to AGENT_TOOLS in shared/config/agent_tool_registry.py, or pass the right '
                       'agent_key to logged_workflow_node(...).',
    UNDECLARED_TOOL: 'Decide which one is right: list the tool under that node in AGENT_TOOLS when the node is meant '
                     'to use it, otherwise remove the call from the node.',
}


class ToolRegistryConformanceEvaluator(BaseEvaluator):
    name = 'tool_registry_conformance'
    category = EvaluationCategory.TOOL_USE
    description = ('Every tool call used a tool known to TOOL_CLASSES, and one that AGENT_TOOLS declares for the '
                   'workflow node that called it.')

    def __init__(self, settings=None, tool_classes=None, agent_tools=None):
        """tool_classes / agent_tools: the registry to compare against (default: the real one)."""
        super().__init__(settings)
        self.tool_classes = TOOL_CLASSES if tool_classes is None else tool_classes
        self.agent_tools = AGENT_TOOLS if agent_tools is None else agent_tools

    def not_applicable_reason(self, run):
        return None if agent_spans(run, SpanKind.TOOL_CALL) else 'the run log has no tool calls'

    def evaluate(self, run):
        calls = agent_spans(run, SpanKind.TOOL_CALL)
        problems = Counter()   # (problem, agent_key, tool) -> number of calls
        for call in calls:
            problem = self.problem_of(self.tool_of(call), self.agent_key_of(run, call))
            if problem:
                problems[(problem, self.agent_key_of(run, call), self.tool_of(call))] += 1
        nonconforming = sum(problems.values())
        details = {'tool_calls': len(calls), 'nonconforming_calls': nonconforming,
                   'tools_used': sorted({self.tool_of(call) for call in calls})}
        if not problems:
            return self.passed(counted(len(calls), 'tool call') + ', all with a tool the registry declares for the '
                               'calling node', details=details)
        findings = [self.finding(problem + ': ' + tool + (' called by ' + agent_key if agent_key else ''),
                                 evidence={'problem': problem, 'tool': tool, 'agent_key': agent_key, 'calls': count})
                    for (problem, agent_key, tool), count in problems.most_common()]
        kinds = sorted({problem for problem, _, _ in problems})
        return self.failed(
            str(nonconforming) + ' of ' + counted(len(calls), 'tool call') + ' did not match the tool registry ('
            + ', '.join(kinds) + ')', score=1.0 - nonconforming / len(calls), findings=findings,
            suggestions=[SUGGESTION_BY_PROBLEM[kind] for kind in kinds], details=details)

    @staticmethod
    def tool_of(call):
        """The `tool` attribute; a log without it falls back to the '<tool>' part of the span name '<tool>.<method>'."""
        return str(call.attribute('tool') or call.name.partition('.')[0])

    @staticmethod
    def agent_key_of(run, call):
        """The node the call is checked against, or None for a call no node is answerable for (see the module
        docstring)."""
        if run.enclosing_span(call, SpanKind.TOOL_CALL) is not None:
            return None
        if call.attribute('agent_key'):
            return str(call.attribute('agent_key'))
        node = run.enclosing_span(call, SpanKind.WORKFLOW_NODE)
        return str(node.attribute('agent_key')) if node is not None and node.attribute('agent_key') else None

    def problem_of(self, tool, agent_key):
        if tool not in self.tool_classes:
            return UNKNOWN_TOOL
        if agent_key is None:
            return None
        if agent_key not in self.agent_tools:
            return UNKNOWN_AGENT_KEY
        return None if tool in self.agent_tools[agent_key] else UNDECLARED_TOOL
