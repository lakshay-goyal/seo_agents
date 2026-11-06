"""Skill-guided LLM writer: relevant principles + one skill -> JSON answer -> validator -> repair loop.

The system prompt holds only the principle sections a skill lists in its `principles:` frontmatter (audit §8: the full
_principles.md was ~19% of input and mostly irrelevant), with numeric limits rendered from `policy.LIMITS` so the prompt
and the validator can never disagree. The system block is marked cacheable when the model layer supports it.

Environment:
  SEO_ONPAGE_TIER      force the starting tier for every skill (default: the skill's `tier:`/`ladder:` frontmatter)
  SEO_ONPAGE_ATTEMPTS  validation attempts per task (default 3; escalation to `mid` only after two failures)
  SEO_ONPAGE_REASONING_EFFORT  reasoning effort for mid-tier writer calls (default `low`)
  SEO_ONPAGE_MAX_TOKENS        reasoning + output cap per call (default 16000)
  SEO_ARTICLE_MAX_TOKENS       the same cap for the article writer (default 24000: a full article is long)
"""

from __future__ import annotations

from functools import lru_cache
import os

from seo_agents.config.models import (ARTICLE_WRITER_MAX_TOKENS, ONPAGE_MID_REASONING_EFFORT, ONPAGE_WRITER_MAX_TOKENS,
                                   skill_model_meta)
from seo_agents.config.prompts import ONPAGE_PROMPTS_DIR
from seo_agents.config.prompts.prompt_files import split_frontmatter
from seo_agents.infrastructure.llm.skill_writer import SkillWriter, split_principle_sections
from seo_agents.onpage.content_studio.article_rules import render_article_limits
from seo_agents.onpage.validation.content_policy import render_limits

SKILLS_DIR = ONPAGE_PROMPTS_DIR
TIERS = ('small', 'haiku', 'mid')


class WriterFailed(RuntimeError):
    def __init__(self, skill, errors):
        super().__init__(skill + ' failed validation: ' + ' | '.join(errors[-3:]))
        self.skill, self.errors = skill, errors


@lru_cache(maxsize=None)
def principle_sections():
    """'## P1 ...' sections of _principles.md keyed by id (P1..P10) plus 'intro' and 'output'."""
    return split_principle_sections(render_limits((SKILLS_DIR / '_principles.md').read_text()), 'P')


@lru_cache(maxsize=None)
def load_skill(name):
    """(system prompt, frontmatter): selected principles + the skill body, limits rendered from policy."""
    meta, body = split_frontmatter((SKILLS_DIR / name / 'SKILL.md').read_text())
    meta = {**meta, **skill_model_meta('onpage.' + name)}  # tier / temperature live in config/models.py
    sections = principle_sections()
    wanted = [p.strip() for p in (meta.get('principles') or '').split(',') if p.strip()]
    parts = [sections['intro']] + [sections[p] for p in wanted if p in sections]
    if meta.get('kind') == 'llm':
        parts.append(sections.get('output', ''))
    body = render_article_limits(render_limits(body.strip()))  # article skills use {{A.NAME}} (content/article_rules)
    return '\n\n'.join(p for p in parts if p) + '\n\n# Skill: ' + name + '\n' + body, meta


def skill_catalog():
    rows = []
    for path in sorted(SKILLS_DIR.glob('*/SKILL.md')):
        _, meta = load_skill(path.parent.name)
        rows.append({'name': meta.get('name', path.parent.name), 'kind': meta.get('kind'), 'tier': meta.get('tier'),
                     'description': meta.get('description'), 'principles': meta.get('principles')})
    return rows


def skill_ladder(name):
    """Tier per attempt: the skill's `tier:`/`ladder:` frontmatter (tools/llm.py helpers), escalating to mid only
    after two validation failures. SEO_ONPAGE_TIER forces the starting tier for every skill."""
    meta = dict(load_skill(name)[1])
    forced = os.getenv('SEO_ONPAGE_TIER')
    if forced:
        meta = {'tier': forced}
    try:
        from seo_agents.infrastructure.llm.model_tiers import ladder_for_skill
        ladder = list(ladder_for_skill(meta, default=(meta.get('tier') or 'mid', meta.get('tier') or 'mid', 'mid')))
        if ladder:
            return ladder
    except Exception:  # noqa: BLE001 - optional helper; local fallback below
        pass
    tier = meta.get('tier') if meta.get('tier') in TIERS else 'mid'
    return [tier, tier, 'mid']


def default_factory(tier, label=None, temperature=0):
    from seo_agents.infrastructure.llm.chat_model_factory import get_chat_model
    # Mid-tier endpoints reject reasoning "none"; small tier answers short structured questions without reasoning.
    effort = (os.getenv('SEO_ONPAGE_REASONING_EFFORT') or ONPAGE_MID_REASONING_EFFORT) if tier == 'mid' else None
    if str(label or '').startswith('onpage:article-writer'):
        max_tokens = int(os.getenv('SEO_ARTICLE_MAX_TOKENS', str(ARTICLE_WRITER_MAX_TOKENS)))
    else:
        max_tokens = int(os.getenv('SEO_ONPAGE_MAX_TOKENS', str(ONPAGE_WRITER_MAX_TOKENS)))
    return get_chat_model(tier, max_tokens=max_tokens, label=label,
                          temperature=temperature, reasoning_effort=effort)


def structured(model, schema, name):
    """Structured output (JSON schema) when the model layer supports it; otherwise the raw model + brace parsing."""
    if not schema:
        return model
    try:
        from seo_agents.infrastructure.llm.prompt_caching import with_json_schema
        return with_json_schema(model, schema, name=name) or model
    except Exception:  # noqa: BLE001
        return model


class ContentWriter(SkillWriter):
    """Tool (model): write(skill, packet, validate, schema=None) -> (validated answer, meta).

    Prompt: config/prompts/onpage/<skill>/SKILL.md; model tier: config/models.py AGENT_MODELS['onpage.<skill>'].
    `model_factory(tier, label[, temperature])` returns a LangChain chat model. The attempt/repair loop is
    infrastructure/llm/skill_writer.py; this class adds JSON-schema output and the length-cap repair turn."""

    label_prefix = 'onpage'
    attempts_env = 'SEO_ONPAGE_ATTEMPTS'

    def __init__(self, model_factory=None, tier=None, attempts=None):
        super().__init__(model_factory or default_factory, tier, attempts)

    def load_skill(self, name):
        return load_skill(name)

    def skill_ladder(self, name):
        return skill_ladder(name)

    def failure(self, skill, errors):
        return WriterFailed(skill, errors)

    def prepare_model(self, model, schema, skill):
        return structured(model, schema, skill)

    def is_repairable(self, error):
        # Validation errors and a length-capped answer get a repair turn.
        return super().is_repairable(error) or 'LengthFinishReason' in type(error).__name__

    def feedback_for(self, error):
        if 'LengthFinishReason' in type(error).__name__:
            return ('Your answer hit the output token limit (too long or repeating). Write the JSON object once, '
                    'compactly, within the word limits; do not repeat sections.')
        return super().feedback_for(error)
