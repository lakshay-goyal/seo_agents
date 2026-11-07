"""LlmOutreachDraftWriter: a model writes a personalised draft from the packet; the deterministic validator decides.

Why a model here (and nowhere else in the stage): turning a specific publisher page plus a specific client page into
two short, natural paragraphs is language work that templates do badly. Everything a draft may claim is still in the
packet, and OutreachDraftValidator rejects invented numbers, manipulation phrases, made-up relationships and
keyword-rich anchors; the repair loop (external_service_clients/openrouter_llm/validated_skill_writer.py) feeds the
rejection back for another attempt, escalating to the mid tier only after two failures.

Prompt: shared/config/prompts/offpage/outreach-draft/SKILL.md (+ _principles.md); model: AGENT_MODELS['offpage.outreach-draft'].

Environment:
    SEO_OFFPAGE_TIER              force the starting tier
    SEO_OFFPAGE_ATTEMPTS          validation attempts per draft (default 3)
    SEO_OFFPAGE_MAX_TOKENS        reasoning + output cap per call (default 4000)
    SEO_OFFPAGE_REASONING_EFFORT  reasoning effort on the mid tier (default low)
"""

from __future__ import annotations

from functools import cache
import os

from seo_agents.external_service_clients.openrouter_llm.validated_skill_writer import ValidatedSkillWriter, split_principle_sections
from seo_agents.off_page_seo.outreach_preparation.outreach_draft_validator import OutreachDraftValidator
from seo_agents.shared.config.llm_model_settings import (OFFPAGE_MID_REASONING_EFFORT, OFFPAGE_WRITER_MAX_TOKENS,
                                                         SKILL_STARTING_TIERS, skill_model_meta)
from seo_agents.shared.config.prompts import OFFPAGE_PROMPTS_DIR
from seo_agents.shared.config.prompts.prompt_file_parser import split_frontmatter

AGENT_PREFIX = 'offpage'
OUTREACH_SKILL = 'outreach-draft'


class OffPageSkillWriterFailed(RuntimeError):
    def __init__(self, skill, errors):
        super().__init__(skill + ' failed validation: ' + ' | '.join(errors[-3:]))
        self.skill, self.errors = skill, errors


@cache
def load_offpage_skill_prompt(name):
    meta, body = split_frontmatter((OFFPAGE_PROMPTS_DIR / name / 'SKILL.md').read_text())
    meta = {**meta, **skill_model_meta(AGENT_PREFIX + '.' + name)}
    sections = split_principle_sections((OFFPAGE_PROMPTS_DIR / '_principles.md').read_text(), 'O')
    wanted = [p.strip() for p in (meta.get('principles') or '').split(',') if p.strip()]
    parts = [sections['intro']] + [sections[p] for p in wanted if p in sections] + [sections.get('output', '')]
    return '\n\n'.join(p for p in parts if p) + '\n\n# Skill: ' + name + '\n' + body.strip(), meta


def offpage_skill_tier_ladder(name):
    meta = dict(load_offpage_skill_prompt(name)[1])
    forced = os.getenv('SEO_OFFPAGE_TIER')
    if forced:
        meta = {'tier': forced}
    from seo_agents.external_service_clients.openrouter_llm.model_tier_selection import ladder_for_skill
    tier = meta.get('tier') if meta.get('tier') in SKILL_STARTING_TIERS else 'mid'
    return list(ladder_for_skill(meta, default=(tier, tier, 'mid')))


def create_offpage_chat_model(tier, label=None, temperature=0):
    from seo_agents.external_service_clients.openrouter_llm.chat_model_factory import get_chat_model
    effort = (os.getenv('SEO_OFFPAGE_REASONING_EFFORT') or OFFPAGE_MID_REASONING_EFFORT) if tier == 'mid' else None
    return get_chat_model(tier, max_tokens=int(os.getenv('SEO_OFFPAGE_MAX_TOKENS', str(OFFPAGE_WRITER_MAX_TOKENS))),
                          label=label, temperature=temperature, reasoning_effort=effort)


class OffPageSkillWriter(ValidatedSkillWriter):
    label_prefix = AGENT_PREFIX
    attempts_env = 'SEO_OFFPAGE_ATTEMPTS'
    packet_json_default = str
    feedback_chars = 600

    def __init__(self, model_factory=None, tier=None, attempts=None):
        super().__init__(model_factory or create_offpage_chat_model, tier, attempts)

    def load_skill(self, name):
        return load_offpage_skill_prompt(name)

    def skill_ladder(self, name):
        return offpage_skill_tier_ladder(name)

    def failure(self, skill, errors):
        return OffPageSkillWriterFailed(skill, errors)


class LlmOutreachDraftWriter:
    """Tool: write(packet) -> validated answer dict; `last_meta` holds tier / attempts / rejected reasons."""

    def __init__(self, skill_writer=None, validator=None):
        self.skill_writer = skill_writer or OffPageSkillWriter()
        self.validator = validator or OutreachDraftValidator()
        self.last_meta = {}

    @property
    def name(self):
        return 'llm:' + str(self.last_meta.get('tier') or 'unknown')

    def write(self, packet):
        answer, meta = self.skill_writer.write(OUTREACH_SKILL, packet, lambda answer: self.validator.validate(answer, packet))
        self.last_meta = meta
        return answer
