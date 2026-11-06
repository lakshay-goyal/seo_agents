"""Shared skill-guided writer loop: system prompt + JSON packet -> model -> validator -> repair turn -> retry.

Used by `onpage/writer/content_writer.py` (ContentWriter) and `keyword_research/generation/llm_writer.py`
(KeywordWriter). Each feature keeps its own prompts, limits, model settings and error policy; this module only
holds the plumbing both of them run:

    split_principle_sections(text, id_prefix)  '## P1 ...' sections of a _principles.md, keyed by id
    system_message(system, model)              cacheable system message (plain SystemMessage as fallback)
    SkillWriter                                the attempt / escalation / repair loop

A subclass sets `label_prefix` and `attempts_env`, and implements `load_skill(name)`, `skill_ladder(name)` and
`failure(skill, errors)`. It may override `prepare_model`, `is_repairable` and `feedback_for`.
"""

from __future__ import annotations

import inspect
import json
import os
import re

from seo_agents.config.prompts.system_prompts import onpage_writer_retry_feedback
from seo_agents.infrastructure.llm.json_parsing import content_text, parse_json_object
from seo_agents.runtime.step_logger import log


def split_principle_sections(text, id_prefix):
    """'## <id_prefix><n> ...' sections keyed by id (e.g. P1..P10) plus 'intro' and 'output' (any other section)."""
    parts = re.split(r'(?m)^## ', text)
    sections = {'intro': parts[0].strip()}
    for part in parts[1:]:
        title = part.split('\n', 1)[0]
        key = title.split()[0] if re.match(re.escape(id_prefix) + r'\d+\b', title) else 'output'
        sections[key] = '## ' + part.strip()
    return sections


def system_message(system, model=None):
    from langchain_core.messages import SystemMessage
    try:
        from seo_agents.infrastructure.llm.prompt_caching import cached_system_message
        return cached_system_message(system, model)
    except Exception:  # noqa: BLE001 - caching helper is optional
        return SystemMessage(content=system)


class SkillWriter:
    """write(skill, packet, validate, schema=None) -> (validated answer, meta).

    `model_factory(tier, label[, temperature])` returns a LangChain chat model (tests pass a fake). Attempt n uses
    tier `ladder[n-1]`; the ladder escalates to `mid` only after two validation failures."""

    label_prefix = ''          # model label '<prefix>:<skill>' and log prefix
    attempts_env = ''          # env var with the attempt count (default 3)
    packet_json_default = None  # `default=` for json.dumps(packet)
    feedback_chars = 400       # error text kept in the repair turn
    repairable_errors = (ValueError, TypeError, KeyError, AttributeError)

    def __init__(self, model_factory, tier=None, attempts=None):
        self.factory = model_factory
        self.tier = tier
        self.attempts = attempts or int(os.getenv(self.attempts_env, '3'))
        try:
            self._temperature_kw = 'temperature' in inspect.signature(self.factory).parameters
        except (TypeError, ValueError):
            self._temperature_kw = False

    # ----------------------------------------------------------- feature hooks
    def load_skill(self, name):
        """(system prompt, frontmatter meta)."""
        raise NotImplementedError

    def skill_ladder(self, name):
        """Tier per attempt."""
        raise NotImplementedError

    def failure(self, skill, errors):
        """Exception raised after the last rejected attempt."""
        raise NotImplementedError

    def prepare_model(self, model, schema, skill):
        return model

    def is_repairable(self, error):
        """True: the answer gets a repair turn. False: the error propagates."""
        return isinstance(error, self.repairable_errors)

    def feedback_for(self, error):
        return type(error).__name__ + ': ' + str(error)[:self.feedback_chars]

    # ------------------------------------------------------------------- loop
    def model(self, tier, label, temperature):
        if self._temperature_kw:
            return self.factory(tier, label, temperature=temperature)
        return self.factory(tier, label)

    def ask(self, model, system, packet, history):
        from langchain_core.messages import AIMessage, HumanMessage
        messages = [system_message(system, getattr(model, 'bound', model)),
                    HumanMessage(content=json.dumps(packet, ensure_ascii=False, default=self.packet_json_default))]
        for raw, feedback in history:
            messages += [AIMessage(content=raw), HumanMessage(content=onpage_writer_retry_feedback(feedback))]
        response = model.invoke(messages)
        if isinstance(response, dict):
            return response
        return content_text(getattr(response, 'content', response))

    def write(self, skill, packet, validate, schema=None):
        system, meta = self.load_skill(skill)
        ladder = [self.tier, self.tier, 'mid'] if self.tier else self.skill_ladder(skill)
        temperature = float(meta.get('temperature', 0))
        history, errors = [], []
        for attempt in range(1, self.attempts + 1):
            # Escalate only after two validation failures, never on the first (audit §13).
            tier = ladder[min(attempt, len(ladder)) - 1]
            raw = ''
            try:
                model = self.prepare_model(self.model(tier, self.label_prefix + ':' + skill, temperature), schema, skill)
                raw = self.ask(model, system, packet, history)
                answer = validate(parse_json_object(raw))
                return answer, {'skill': skill, 'tier': tier, 'attempts': attempt, 'errors': errors}
            except Exception as error:  # noqa: BLE001 - only repairable errors get another turn
                if not self.is_repairable(error):
                    raise
                feedback = self.feedback_for(error)
                errors.append(feedback)
                history.append((raw if isinstance(raw, str) and raw else json.dumps(raw) if isinstance(raw, dict) else '{}',
                                feedback))
                log(f'{self.label_prefix} {skill}: attempt {attempt} rejected: {feedback[:160]}')
        raise self.failure(skill, errors)
