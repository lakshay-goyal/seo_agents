"""ModelCostBudgetEvaluator: what did the run's model calls cost, and was that inside the budget?

    cost    sum of `cost_usd` over the agent's model calls   vs  SEO_EVAL_MAX_COST_USD     (default 2.0)
    calls   number of model calls                            vs  SEO_EVAL_MAX_MODEL_CALLS  (default 400)

The score is budget / actual for the worst of the two (1.0 when both are inside their budget).

`cost_usd` is only in the log when the price of the model is configured. When NO call reported a cost the evaluator
passes on the call budget alone and says, as an info finding, that the cost is unknown: an unknown cost is not a zero
cost, and not a failure of the agent either. When only some calls reported one, the total is a lower bound and the
finding says so.

The details hold the cost per model, the most expensive label (where a cheaper tier or a shorter prompt pays off
first) and the cache hit rate (cached input tokens / input tokens).
"""

from seo_agents.agent_evaluation.evaluation_domain_models import SEVERITY_INFO, EvaluationCategory
from seo_agents.agent_evaluation.evaluation_framework.base_evaluator import BaseEvaluator
from seo_agents.agent_evaluation.trajectory_evaluators.evaluator_helpers import agent_spans, counted, ratio
from seo_agents.shared.observability.agent_run_event import SpanKind


class ModelCostBudgetEvaluator(BaseEvaluator):
    name = 'model_cost_budget'
    category = EvaluationCategory.COST_AND_LATENCY
    description = ('The model calls of the run cost at most SEO_EVAL_MAX_COST_USD and there were at most '
                   'SEO_EVAL_MAX_MODEL_CALLS of them.')

    def not_applicable_reason(self, run):
        return None if agent_spans(run, SpanKind.MODEL_CALL) else 'the run log has no model calls'

    def evaluate(self, run):
        calls = agent_spans(run, SpanKind.MODEL_CALL)
        priced = [call for call in calls if isinstance(call.attribute('cost_usd'), (int, float))]
        cost = round(sum(call.attribute('cost_usd') for call in priced), 6) if priced else None
        cost_budget, call_budget = self.settings.max_cost_usd, self.settings.max_model_calls
        cost_by_label = self.cost_by(priced, lambda call: call.name)
        input_tokens = sum(int(call.attribute('input_tokens') or 0) for call in calls)
        cached_tokens = sum(int(call.attribute('cached_input_tokens') or 0) for call in calls)
        details = {'model_calls': len(calls), 'call_budget': call_budget, 'cost_usd': cost, 'cost_budget_usd': cost_budget,
                   'calls_without_cost': len(calls) - len(priced),
                   'cost_by_model': self.cost_by(priced, lambda call: str(call.attribute('model') or 'unknown')),
                   'most_expensive_label': next(iter(cost_by_label), None),
                   'cache_hit_rate': round(ratio(cached_tokens, input_tokens), 4)}
        findings, suggestions, budget_ratios = [], [], [1.0]
        if cost is not None and cost > cost_budget:
            budget_ratios.append(cost_budget / cost)
            findings.append(self.finding('model cost $' + str(cost) + ' is over the budget of $' + str(cost_budget),
                                         evidence={'cost_usd': cost, 'cost_by_label': cost_by_label}))
            suggestions.append('The most expensive label is ' + str(details['most_expensive_label']) + ': move it to '
                               'a cheaper tier, shorten its prompt, or make fewer calls; then raise '
                               'SEO_EVAL_MAX_COST_USD if the remaining cost is justified.')
        if len(calls) > call_budget:
            budget_ratios.append(call_budget / len(calls))
            findings.append(self.finding(counted(len(calls), 'model call') + ' is over the budget of '
                                         + str(call_budget), evidence={'model_calls': len(calls)}))
            suggestions.append('Batch several items into one model call, or cap the pages the run works on.')
        if len(priced) < len(calls):
            findings.append(self.finding(
                'the cost is unknown: no model call reported cost_usd (model prices are not configured)' if not priced
                else str(len(calls) - len(priced)) + ' of ' + counted(len(calls), 'model call') + ' reported no '
                'cost_usd: the total is a lower bound', severity=SEVERITY_INFO,
                evidence={'calls_without_cost': len(calls) - len(priced)}))
        summary = (counted(len(calls), 'model call') + ' (budget ' + str(call_budget) + '), cost '
                   + ('unknown' if cost is None else '$' + str(cost)) + ' (budget $' + str(cost_budget) + ')')
        if len(budget_ratios) > 1:
            return self.failed('over budget: ' + summary, score=min(budget_ratios), findings=findings,
                               suggestions=suggestions, details=details)
        return self.passed('within budget: ' + summary, findings=findings, details=details)

    @staticmethod
    def cost_by(priced_calls, key_of):
        """{key: cost in USD}, the most expensive first."""
        totals = {}
        for call in priced_calls:
            totals[key_of(call)] = round(totals.get(key_of(call), 0.0) + call.attribute('cost_usd'), 6)
        return dict(sorted(totals.items(), key=lambda item: item[1], reverse=True))
