"""ModelOutputFaithfulnessJudge: did the agent's model calls answer FROM the packet they were given?

Every content-producing call of the agent has the same contract: "use only the JSON packet; do not invent facts".
The validators catch what code can catch (lengths, required keys, numbers without a source). This judge reads a
sample of calls - what went in, what came out - and looks for what code misses: an invented fact, number or URL,
an answer that ignores an instruction, an answer in the wrong format.

Evidence (rubric 'model-output-faithfulness'):
    model_calls_total / model_calls_with_prompt     how many calls the agent made / how many the log holds in full
    samples    [{'label', 'stage', 'model', 'tier', 'finish_reason',
                 'instructions'   the system prompt of the call (excerpt),
                 'input'          the packet the model was given (excerpt),
                 'completion'     what the model answered (excerpt),
                 'truncated': {'instructions', 'input', 'completion'}}]     True = that text is cut; the judge must
                                                                            not call a fact "invented" when the
                                                                            part that could hold it is missing

Sampling: calls whose label starts with 'onpage:', 'keyword_research:' or 'offpage:' are preferred (they write what
the site owner reads); one call per label first, so different skills are covered before one skill is seen twice.

Skipped when the agent made no model calls, or when prompts were not logged (SEO_RUN_LOG_PROMPTS=0).
"""

from seo_agents.agent_evaluation.evaluation_domain_models import EvaluationCategory
from seo_agents.agent_evaluation.llm_judge.graded_run_activity import GradedRunActivity
from seo_agents.agent_evaluation.llm_judge_evaluators.base_llm_judge_evaluator import BaseLlmJudgeEvaluator
from seo_agents.agent_evaluation.llm_judge_evaluators.evidence_sampling import (as_json_text, evenly_spread_sample,
                                                                                shorten_text)
from seo_agents.external_service_clients.openrouter_llm.model_reply_json_parsing import content_text
from seo_agents.shared.observability.agent_run_event import SpanKind

CONTENT_LABEL_PREFIXES = ('onpage:', 'keyword_research:', 'offpage:')
TRUNCATION_SIGN = '... [+'           # written by the run log's PayloadSummarizer and by shorten_text() when a text is cut
INSTRUCTIONS_SHARE, INPUT_SHARE, COMPLETION_SHARE = 0.30, 0.45, 0.25     # of the characters one sample may use


def message_role(message):
    """'system', 'user', ... of one logged message (LangChain calls the same field `type`)."""
    return str(message.get('role') or message.get('type') or 'message')


class ModelOutputFaithfulnessJudge(BaseLlmJudgeEvaluator):
    name = 'model_output_faithfulness_judge'
    rubric_name = 'model-output-faithfulness'
    category = EvaluationCategory.MODEL_USE
    stage = 'pipeline'
    description = 'Are the model completions grounded in the packet they were given, and do they follow its instructions?'

    def evidence_missing_reason(self, run):
        if not GradedRunActivity(run).spans(kind=SpanKind.MODEL_CALL):
            return 'the agent made no model calls'
        if not self.calls_with_prompt_and_completion(run):
            return ('no model call has both its prompt and its completion in the run log '
                    '(prompts are not logged when SEO_RUN_LOG_PROMPTS=0)')
        return None

    def collect_evidence(self, run):
        gradable = self.calls_with_prompt_and_completion(run)
        if not gradable:
            return None
        return {'model_calls_total': len(GradedRunActivity(run).spans(kind=SpanKind.MODEL_CALL)),
                'model_calls_with_prompt': len(gradable),
                'samples': [self.sample_of(call) for call in self.sampled_calls(gradable)]}

    # ------------------------------------------------------------------ which calls
    @staticmethod
    def calls_with_prompt_and_completion(run):
        """The agent's successful model calls whose input and output are both in the log."""
        return [call for call in GradedRunActivity(run).spans(kind=SpanKind.MODEL_CALL)
                if call.succeeded and call.input not in (None, '', [], {}) and call.output not in (None, '', [], {})]

    def sampled_calls(self, calls):
        """At most sample_size calls: content-producing labels when there are any, one call per label per round."""
        preferred = [call for call in calls if call.name.startswith(CONTENT_LABEL_PREFIXES)]
        by_label = {}
        for call in preferred or calls:
            by_label.setdefault(call.name, []).append(call)
        spread_by_label = [evenly_spread_sample(group, self.sample_size()) for group in by_label.values()]
        sampled = []
        for round_number in range(self.sample_size()):
            for group in spread_by_label:
                if round_number < len(group) and len(sampled) < self.sample_size():
                    sampled.append(group[round_number])
        return sampled

    # ------------------------------------------------------------------ one sample
    def sample_of(self, call):
        instructions, model_input = self.prompt_parts(call.input)
        budget = self.chars_per_sample()
        texts = {'instructions': shorten_text(instructions, int(budget * INSTRUCTIONS_SHARE)),
                 'input': shorten_text(model_input, int(budget * INPUT_SHARE)),
                 'completion': shorten_text(as_json_text(call.output), int(budget * COMPLETION_SHARE))}
        return {'label': call.name, 'stage': call.stage, 'model': call.attribute('model'), 'tier': call.attribute('tier'),
                'finish_reason': call.attribute('finish_reason'), **texts,
                'truncated': {key: TRUNCATION_SIGN in text for key, text in texts.items()}}

    @staticmethod
    def prompt_parts(logged_input):
        """(system prompt text, everything else) from the logged input of a model call. The log normally holds the
        messages as [{'role', 'content'}]; anything else (a summary string, an odd shape) is returned as the input."""
        if isinstance(logged_input, str):
            return '', logged_input
        messages = [message for message in logged_input if isinstance(message, dict) and 'content' in message] \
            if isinstance(logged_input, list) else []
        if not messages:
            return '', as_json_text(logged_input)
        system = [str(content_text(message['content'])) for message in messages if message_role(message) == 'system']
        others = [message_role(message) + ': ' + str(content_text(message['content']))
                  for message in messages if message_role(message) != 'system']
        return '\n'.join(system), '\n'.join(others)
