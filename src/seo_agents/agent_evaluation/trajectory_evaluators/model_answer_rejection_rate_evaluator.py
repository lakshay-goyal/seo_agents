"""ModelAnswerRejectionRateEvaluator: how often did the agent throw a model answer away and ask again?

Every writer validates the model's answer (schema, length limits, banned phrases, facts). A rejected answer is logged
as a `validation_rejected` point named '<writer>:<skill>' and the call is repeated, on a stronger tier after a few
attempts. Each rejection is a model call paid for nothing, and a skill that is rejected often has a prompt or a
schema the model cannot satisfy.

    rejection rate = rejected answers / model calls;  passes while it is at most SEO_EVAL_MAX_REJECTION_RATE
    (default 0.30); score = 1 - rate

Also reported, per skill (as warnings that do not fail the evaluator on their own):
    needed the last attempt    a rejection with attempt >= 3: one more and the skill would have produced nothing
    escalated tier             rejections on more than one model tier: the cheap tier could not do the job
"""

from seo_agents.agent_evaluation.evaluation_domain_models import SEVERITY_INFO, SEVERITY_WARNING, EvaluationCategory
from seo_agents.agent_evaluation.evaluation_framework.base_evaluator import BaseEvaluator
from seo_agents.agent_evaluation.trajectory_evaluators.evaluator_helpers import (agent_point_events, agent_spans,
                                                                                 counted, ratio, short_text)
from seo_agents.shared.observability.agent_run_event import PointKind, SpanKind

LAST_ATTEMPT = 3


class ModelAnswerRejectionRateEvaluator(BaseEvaluator):
    name = 'model_answer_rejection_rate'
    category = EvaluationCategory.MODEL_USE
    description = ('The share of model answers rejected by validation is at most SEO_EVAL_MAX_REJECTION_RATE; skills '
                   'that needed their last attempt or a stronger tier are named.')

    def not_applicable_reason(self, run):
        if agent_spans(run, SpanKind.MODEL_CALL) or agent_point_events(run, PointKind.VALIDATION_REJECTED):
            return None
        return 'the run log has no model calls and no rejected answers'

    def evaluate(self, run):
        rejections = agent_point_events(run, PointKind.VALIDATION_REJECTED)
        model_calls = len(agent_spans(run, SpanKind.MODEL_CALL))
        # Every rejected answer came from a model call; a log with fewer model calls than rejections is missing some.
        rejection_rate = ratio(len(rejections), max(model_calls, len(rejections)))
        allowed_rate = self.settings.max_rejection_rate
        over_budget = rejection_rate > allowed_rate
        skills = self.rejections_by_skill(rejections)
        details = {'model_calls': model_calls, 'rejected_answers': len(rejections),
                   'rejection_rate': round(rejection_rate, 4), 'allowed_rate': allowed_rate,
                   'rejections_by_skill': {skill: row['rejections'] for skill, row in skills.items()}}
        summary = (str(len(rejections)) + ' rejected answers for ' + counted(model_calls, 'model call') + ' ('
                   + str(round(rejection_rate * 100, 1)) + '%, allowed ' + str(round(allowed_rate * 100, 1)) + '%)')
        findings = [self.finding_for(skill, row, over_budget) for skill, row in skills.items()]
        if not over_budget:
            return self.passed(summary, score=1.0 - rejection_rate, findings=findings, details=details)
        worst = next(iter(skills))
        suggestion = ('Fix the prompt or the answer schema of ' + worst + ' first ('
                      + counted(skills[worst]['rejections'], 'rejection') + '; first feedback: '
                      + skills[worst]['first_feedback'] + '): put the rule the validator enforces into the prompt with '
                      'an example, or relax a rule the model cannot meet.')
        return self.failed(summary + '; worst skill: ' + worst, score=1.0 - rejection_rate, findings=findings,
                           details=details, suggestions=[suggestion])

    @staticmethod
    def rejections_by_skill(rejections):
        """{'<writer>:<skill>': {'rejections', 'highest_attempt', 'tiers', 'first_feedback'}}, most rejected first."""
        rows = {}
        for event in rejections:
            feedback = event.attributes.get('feedback') or event.message or 'no feedback was logged'
            row = rows.setdefault(event.name, {'rejections': 0, 'highest_attempt': 0, 'tiers': [],
                                               'first_feedback': short_text(feedback)})
            row['rejections'] += 1
            attempt = event.attributes.get('attempt')
            row['highest_attempt'] = max(row['highest_attempt'], attempt if isinstance(attempt, int) else 0)
            tier = event.attributes.get('tier')
            if tier and tier not in row['tiers']:
                row['tiers'].append(tier)
        return dict(sorted(rows.items(), key=lambda item: item[1]['rejections'], reverse=True))

    def finding_for(self, skill, row, over_budget):
        flags = []
        if row['highest_attempt'] >= LAST_ATTEMPT:
            flags.append('needed the last attempt (attempt ' + str(row['highest_attempt']) + ')')
        if len(row['tiers']) > 1:
            flags.append('escalated tier (' + ' -> '.join(row['tiers']) + ')')
        severity = SEVERITY_WARNING if flags or over_budget else SEVERITY_INFO
        return self.finding(skill + ': ' + counted(row['rejections'], 'rejected answer')
                            + ('; ' + '; '.join(flags) if flags else ''), severity=severity,
                            evidence={'skill': skill, **row})
