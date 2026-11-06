"""Skill-guided keyword-research writer: selected principles + one skill -> JSON -> validator -> repair loop.

Shares the attempt/repair loop with onpage/writer/content_writer.py (infrastructure/llm/skill_writer.py) but reads its prompts from
config/prompts/keyword_research/, its model settings from AGENT_MODELS['keyword_research.<skill>'] and labels usage
'keyword_research:<skill>'. Numeric limits in the prompts are rendered from candidate_validation.LIMITS.

Environment:
  SEO_KEYWORD_TIER              force the starting tier for every keyword skill
  SEO_KEYWORD_ATTEMPTS          validation attempts per call (default 3; escalation to `mid` only after two failures)
  SEO_KEYWORD_REASONING_EFFORT  reasoning effort for mid-tier calls (default `low`; mid endpoints reject `none`)
  SEO_KEYWORD_MAX_TOKENS        reasoning + output cap per call (default 12000)
"""

from __future__ import annotations

from functools import lru_cache
import os
import re

from seo_agents.keyword_research.generation.candidate_validation import LIMITS
from seo_agents.config.models import KEYWORD_MID_REASONING_EFFORT, KEYWORD_WRITER_MAX_TOKENS, skill_model_meta
from seo_agents.config.prompts import KEYWORD_RESEARCH_PROMPTS_DIR
from seo_agents.config.prompts.prompt_files import split_frontmatter
from seo_agents.infrastructure.llm.skill_writer import SkillWriter, split_principle_sections

SKILLS_DIR = KEYWORD_RESEARCH_PROMPTS_DIR
AGENT_PREFIX = 'keyword_research'
TIERS = ('small', 'haiku', 'mid')


class KeywordWriterFailed(RuntimeError):
    def __init__(self, skill, errors):
        super().__init__(skill + ' failed validation: ' + ' | '.join(errors[-3:]))
        self.skill, self.errors = skill, errors


def render_limits(text):
    return re.sub(r'\{\{(\w+)\}\}', lambda m: str(LIMITS.get(m.group(1), m.group(0))), text)


@lru_cache(maxsize=None)
def principle_sections():
    """'## K1 ...' sections of _principles.md keyed by id (K1..Kn) plus 'intro' and 'output'."""
    return split_principle_sections(render_limits((SKILLS_DIR / '_principles.md').read_text()), 'K')


@lru_cache(maxsize=None)
def load_skill(name):
    """(system prompt, meta): selected principles + the skill body; model settings from config/models.py."""
    meta, body = split_frontmatter((SKILLS_DIR / name / 'SKILL.md').read_text())
    meta = {**meta, **skill_model_meta(AGENT_PREFIX + '.' + name)}
    sections = principle_sections()
    wanted = [p.strip() for p in (meta.get('principles') or '').split(',') if p.strip()]
    parts = [sections['intro']] + [sections[p] for p in wanted if p in sections] + [sections.get('output', '')]
    return '\n\n'.join(p for p in parts if p) + '\n\n# Skill: ' + name + '\n' + render_limits(body.strip()), meta


def skill_ladder(name):
    meta = dict(load_skill(name)[1])
    forced = os.getenv('SEO_KEYWORD_TIER')
    if forced:
        meta = {'tier': forced}
    from seo_agents.infrastructure.llm.model_tiers import ladder_for_skill
    tier = meta.get('tier') if meta.get('tier') in TIERS else 'mid'
    return list(ladder_for_skill(meta, default=(tier, tier, 'mid')))


def default_factory(tier, label=None, temperature=0):
    from seo_agents.infrastructure.llm.chat_model_factory import get_chat_model
    # Mid-tier endpoints reject reasoning "none" (the .env global); small tier answers without reasoning.
    effort = (os.getenv('SEO_KEYWORD_REASONING_EFFORT') or KEYWORD_MID_REASONING_EFFORT) if tier == 'mid' else None
    return get_chat_model(tier, max_tokens=int(os.getenv('SEO_KEYWORD_MAX_TOKENS', str(KEYWORD_WRITER_MAX_TOKENS))),
                          label=label, temperature=temperature, reasoning_effort=effort)


class KeywordWriter(SkillWriter):
    """write(skill, packet, validate) -> (validated answer, meta).

    Prompt: config/prompts/keyword_research/<skill>/SKILL.md; model: AGENT_MODELS['keyword_research.<skill>'].
    `model_factory(tier, label[, temperature])` returns a LangChain chat model (tests pass a fake). The attempt/repair
    loop is infrastructure/llm/skill_writer.py."""

    label_prefix = AGENT_PREFIX
    attempts_env = 'SEO_KEYWORD_ATTEMPTS'
    packet_json_default = str
    feedback_chars = 1200

    def __init__(self, model_factory=None, tier=None, attempts=None):
        super().__init__(model_factory or default_factory, tier, attempts)

    def load_skill(self, name):
        return load_skill(name)

    def skill_ladder(self, name):
        return skill_ladder(name)

    def failure(self, skill, errors):
        return KeywordWriterFailed(skill, errors)
