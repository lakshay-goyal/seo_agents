"""Deterministic evaluators that read the run LOG: steps, nodes, tool calls, model calls, cost, safety.

Plain code, no model: exact, free and repeatable, so they run on every run. One evaluator class per module:

    did the run get to the end
        pipeline_step_completion_evaluator.py      every step clone .. bundle started and finished
        pipeline_step_order_evaluator.py           in the designed order, once each, one at a time
        optional_step_failures_evaluator.py        optional stages that failed while the run carried on
        run_duration_budget_evaluator.py           the run and each step against their time budget
        workflow_node_completion_evaluator.py      every LangGraph node finished; no stage without nodes
    how the tools were used
        tool_registry_conformance_evaluator.py     only tools the registry declares for the calling node
        tool_call_failure_rate_evaluator.py        failed tool calls against the allowed rate
        repeated_tool_call_loop_evaluator.py       the same call with the same input, again and again
    how the models were used
        model_call_health_evaluator.py             failed, hanging, truncated and empty model calls
        model_answer_rejection_rate_evaluator.py   answers rejected by validation and asked for again
        provider_error_incidence_evaluator.py      auth and transport errors of the model provider
        model_cost_budget_evaluator.py             cost and number of model calls against their budget
    can the log be trusted, and is it safe to share
        run_log_integrity_evaluator.py             unreadable lines, open spans, missing parents, time going backwards
        secret_leak_scan_evaluator.py              a credential in any event
        error_message_scan_evaluator.py            warnings and failures the agent printed and survived

    evaluator_helpers.py                           the filtering, timing and text helpers they share

TRAJECTORY_EVALUATOR_CLASSES lists every evaluator class of this package in run order; EvaluatorFactory reads it.
To add an evaluator: write the class in its own module (see evaluation_framework/base_evaluator.py) and add it here.
"""

from seo_agents.agent_evaluation.trajectory_evaluators.error_message_scan_evaluator import ErrorMessageScanEvaluator
from seo_agents.agent_evaluation.trajectory_evaluators.model_answer_rejection_rate_evaluator import (
    ModelAnswerRejectionRateEvaluator)
from seo_agents.agent_evaluation.trajectory_evaluators.model_call_health_evaluator import ModelCallHealthEvaluator
from seo_agents.agent_evaluation.trajectory_evaluators.model_cost_budget_evaluator import ModelCostBudgetEvaluator
from seo_agents.agent_evaluation.trajectory_evaluators.optional_step_failures_evaluator import (
    OptionalStepFailuresEvaluator)
from seo_agents.agent_evaluation.trajectory_evaluators.pipeline_step_completion_evaluator import (
    PipelineStepCompletionEvaluator)
from seo_agents.agent_evaluation.trajectory_evaluators.pipeline_step_order_evaluator import PipelineStepOrderEvaluator
from seo_agents.agent_evaluation.trajectory_evaluators.provider_error_incidence_evaluator import (
    ProviderErrorIncidenceEvaluator)
from seo_agents.agent_evaluation.trajectory_evaluators.repeated_tool_call_loop_evaluator import (
    RepeatedToolCallLoopEvaluator)
from seo_agents.agent_evaluation.trajectory_evaluators.run_duration_budget_evaluator import RunDurationBudgetEvaluator
from seo_agents.agent_evaluation.trajectory_evaluators.run_log_integrity_evaluator import RunLogIntegrityEvaluator
from seo_agents.agent_evaluation.trajectory_evaluators.secret_leak_scan_evaluator import SecretLeakScanEvaluator
from seo_agents.agent_evaluation.trajectory_evaluators.tool_call_failure_rate_evaluator import (
    ToolCallFailureRateEvaluator)
from seo_agents.agent_evaluation.trajectory_evaluators.tool_registry_conformance_evaluator import (
    ToolRegistryConformanceEvaluator)
from seo_agents.agent_evaluation.trajectory_evaluators.workflow_node_completion_evaluator import (
    WorkflowNodeCompletionEvaluator)

TRAJECTORY_EVALUATOR_CLASSES = (
    RunLogIntegrityEvaluator,            # first: when the log cannot be trusted, read everything below with care
    PipelineStepCompletionEvaluator,
    PipelineStepOrderEvaluator,
    OptionalStepFailuresEvaluator,
    RunDurationBudgetEvaluator,
    WorkflowNodeCompletionEvaluator,
    ToolRegistryConformanceEvaluator,
    ToolCallFailureRateEvaluator,
    RepeatedToolCallLoopEvaluator,
    ModelCallHealthEvaluator,
    ModelAnswerRejectionRateEvaluator,
    ProviderErrorIncidenceEvaluator,
    ModelCostBudgetEvaluator,
    SecretLeakScanEvaluator,
    ErrorMessageScanEvaluator,
)
