"""Skill-guided keyword-research writer: selected principles + one skill -> JSON -> validator -> repair loop.

Shares the attempt/repair loop with seo_optimization/llm_content_writer/content_writer.py (both subclass
external_service_clients/openrouter_llm/validated_skill_writer.py) but reads its prompts from
shared/config/prompts/keyword_research/, its model settings from AGENT_MODELS['keyword_research.<skill>'] and labels usage
'keyword_research:<skill>'. Numeric limits in the prompts are rendered from keyword_generation_limits.KEYWORD_GENERATION_LIMITS.

Settings (utils/config.py; an environment variable of the same name overrides each):
  SEO_KEYWORD_TIER              force the starting tier for every keyword skill
  SEO_KEYWORD_ATTEMPTS          validation attempts per call (default 3; escalation to `mid` only after two failures)
  SEO_KEYWORD_REASONING_EFFORT  reasoning effort for mid-tier calls (default `low`; mid endpoints reject `none`)
  SEO_KEYWORD_MAX_TOKENS        reasoning + output cap per call (default 12000)
"""

from __future__ import annotations

from functools import lru_cache
import re

from seo_agents.keyword_research.keyword_candidate_generation.keyword_generation_limits import KEYWORD_GENERATION_LIMITS
from seo_agents.shared.config.llm_model_settings import SKILL_STARTING_TIERS, skill_model_meta
from seo_agents.shared.config.prompts import KEYWORD_RESEARCH_PROMPTS_DIR
from seo_agents.shared.config.prompts.prompt_file_parser import split_frontmatter
from seo_agents.external_service_clients.openrouter_llm.validated_skill_writer import ValidatedSkillWriter, split_principle_sections
from seo_agents.utils.config import setting_int, setting_text

AGENT_PREFIX = 'keyword_research'


class KeywordSkillWriterFailed(RuntimeError):
    def __init__(self, skill, errors):
        super().__init__(skill + ' failed validation: ' + ' | '.join(errors[-3:]))
        self.skill, self.errors = skill, errors


def render_keyword_limit_placeholders(text):
    """Replace `{{NAME}}` in a prompt with KEYWORD_GENERATION_LIMITS[NAME] (unknown names are kept)."""
    return re.sub(r'\{\{(\w+)\}\}', lambda m: str(KEYWORD_GENERATION_LIMITS.get(m.group(1), m.group(0))), text)


@lru_cache(maxsize=None)
def keyword_principle_sections():
    """'## K1 ...' sections of _principles.md keyed by id (K1..Kn) plus 'intro' and 'output'."""
    return split_principle_sections(render_keyword_limit_placeholders((KEYWORD_RESEARCH_PROMPTS_DIR / '_principles.md').read_text()), 'K')


@lru_cache(maxsize=None)
def load_keyword_skill_prompt(name):
    """(system prompt, meta): selected principles + the skill body; model settings from shared/config/llm_model_settings.py."""
    meta, body = split_frontmatter((KEYWORD_RESEARCH_PROMPTS_DIR / name / 'SKILL.md').read_text())
    meta = {**meta, **skill_model_meta(AGENT_PREFIX + '.' + name)}
    sections = keyword_principle_sections()
    wanted = [p.strip() for p in (meta.get('principles') or '').split(',') if p.strip()]
    parts = [sections['intro']] + [sections[p] for p in wanted if p in sections] + [sections.get('output', '')]
    return '\n\n'.join(p for p in parts if p) + '\n\n# Skill: ' + name + '\n' + render_keyword_limit_placeholders(body.strip()), meta


def keyword_skill_tier_ladder(name):
    """Tier per attempt for a keyword skill (frontmatter ladder; SEO_KEYWORD_TIER forces the starting tier)."""
    meta = dict(load_keyword_skill_prompt(name)[1])
    forced = setting_text('SEO_KEYWORD_TIER')
    if forced:
        meta = {'tier': forced}
    from seo_agents.external_service_clients.openrouter_llm.model_tier_selection import ladder_for_skill
    tier = meta.get('tier') if meta.get('tier') in SKILL_STARTING_TIERS else 'mid'
    return list(ladder_for_skill(meta, default=(tier, tier, 'mid')))


def create_keyword_chat_model(tier, label=None, temperature=0):
    """Chat model for keyword skills: SEO_KEYWORD_MAX_TOKENS cap, reasoning effort only on the mid tier."""
    from seo_agents.external_service_clients.openrouter_llm.chat_model_factory import get_chat_model
    # Mid-tier endpoints reject reasoning "none" (the global OPENROUTER_REASONING_EFFORT); small tier answers without reasoning.
    effort = setting_text('SEO_KEYWORD_REASONING_EFFORT', empty_means_default=True) if tier == 'mid' else None
    return get_chat_model(tier, max_tokens=setting_int('SEO_KEYWORD_MAX_TOKENS'),
                          label=label, temperature=temperature, reasoning_effort=effort)


class KeywordSkillWriter(ValidatedSkillWriter):
    """write(skill, packet, validate) -> (validated answer, meta).

    Prompt: shared/config/prompts/keyword_research/<skill>/SKILL.md; model: AGENT_MODELS['keyword_research.<skill>'].
    `model_factory(tier, label[, temperature])` returns a LangChain chat model (tests pass a fake). The attempt/repair
    loop is external_service_clients/openrouter_llm/validated_skill_writer.py."""

    label_prefix = AGENT_PREFIX
    attempts_env = 'SEO_KEYWORD_ATTEMPTS'
    packet_json_default = str
    feedback_chars = 1200

    def __init__(self, model_factory=None, tier=None, attempts=None):
        super().__init__(model_factory or create_keyword_chat_model, tier, attempts)

    def load_skill(self, name):
        return load_keyword_skill_prompt(name)

    def skill_ladder(self, name):
        return keyword_skill_tier_ladder(name)

    def failure(self, skill, errors):
        return KeywordSkillWriterFailed(skill, errors)
