"""Skill-guided LLM writer: relevant principles + one skill -> JSON answer -> validator -> repair loop.

The system prompt holds only the principle sections a skill lists in its `principles:` frontmatter (audit §8: the full
_principles.md was ~19% of input and mostly irrelevant), with numeric limits rendered from `content_policy.PAGE_CONTENT_LIMITS` so the prompt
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

from seo_agents.shared.config.llm_model_settings import (ARTICLE_WRITER_MAX_TOKENS, ONPAGE_MID_REASONING_EFFORT, ONPAGE_WRITER_MAX_TOKENS,
                                   SKILL_STARTING_TIERS, skill_model_meta)
from seo_agents.shared.config.prompts import ONPAGE_PROMPTS_DIR
from seo_agents.shared.config.prompts.prompt_file_parser import split_frontmatter
from seo_agents.external_service_clients.openrouter_llm.validated_skill_writer import ValidatedSkillWriter, split_principle_sections
from seo_agents.seo_optimization.content_validation.content_policy import render_article_limits, render_content_limit_placeholders


class WriterFailed(RuntimeError):
    def __init__(self, skill, errors):
        super().__init__(skill + ' failed validation: ' + ' | '.join(errors[-3:]))
        self.skill, self.errors = skill, errors


@lru_cache(maxsize=None)
def onpage_principle_sections():
    """'## P1 ...' sections of _principles.md keyed by id (P1..P10) plus 'intro' and 'output'."""
    return split_principle_sections(render_content_limit_placeholders((ONPAGE_PROMPTS_DIR / '_principles.md').read_text()), 'P')


@lru_cache(maxsize=None)
def load_onpage_skill_prompt(name):
    """(system prompt, frontmatter): selected principles + the skill body, limits rendered from policy."""
    meta, body = split_frontmatter((ONPAGE_PROMPTS_DIR / name / 'SKILL.md').read_text())
    meta = {**meta, **skill_model_meta('onpage.' + name)}  # tier / temperature live in shared/config/llm_model_settings.py
    sections = onpage_principle_sections()
    wanted = [p.strip() for p in (meta.get('principles') or '').split(',') if p.strip()]
    parts = [sections['intro']] + [sections[p] for p in wanted if p in sections]
    if meta.get('kind') == 'llm':
        parts.append(sections.get('output', ''))
    body = render_article_limits(render_content_limit_placeholders(body.strip()))  # article skills use {{A.NAME}} (content_policy.ARTICLE_LIMITS)
    return '\n\n'.join(p for p in parts if p) + '\n\n# Skill: ' + name + '\n' + body, meta


def skill_catalog():
    rows = []
    for path in sorted(ONPAGE_PROMPTS_DIR.glob('*/SKILL.md')):
        _, meta = load_onpage_skill_prompt(path.parent.name)
        rows.append({'name': meta.get('name', path.parent.name), 'kind': meta.get('kind'), 'tier': meta.get('tier'),
                     'description': meta.get('description'), 'principles': meta.get('principles')})
    return rows


def onpage_skill_tier_ladder(name):
    """Tier per attempt: the skill's `tier:`/`ladder:` frontmatter (external_service_clients/openrouter_llm/model_tier_selection.ladder_for_skill),
    escalating to mid only after two validation failures. SEO_ONPAGE_TIER forces the starting tier for every skill."""
    meta = dict(load_onpage_skill_prompt(name)[1])
    forced = os.getenv('SEO_ONPAGE_TIER')
    if forced:
        meta = {'tier': forced}
    try:
        from seo_agents.external_service_clients.openrouter_llm.model_tier_selection import ladder_for_skill
        ladder = list(ladder_for_skill(meta, default=(meta.get('tier') or 'mid', meta.get('tier') or 'mid', 'mid')))
        if ladder:
            return ladder
    except Exception:  # noqa: BLE001 - optional helper; local fallback below
        pass
    tier = meta.get('tier') if meta.get('tier') in SKILL_STARTING_TIERS else 'mid'
    return [tier, tier, 'mid']


def create_onpage_chat_model(tier, label=None, temperature=0):
    """Chat model for on-page skills: article or on-page max-token cap, reasoning effort only on the mid tier."""
    from seo_agents.external_service_clients.openrouter_llm.chat_model_factory import get_chat_model
    # Mid-tier endpoints reject reasoning "none"; small tier answers short structured questions without reasoning.
    effort = (os.getenv('SEO_ONPAGE_REASONING_EFFORT') or ONPAGE_MID_REASONING_EFFORT) if tier == 'mid' else None
    if str(label or '').startswith('onpage:article-writer'):
        max_tokens = int(os.getenv('SEO_ARTICLE_MAX_TOKENS', str(ARTICLE_WRITER_MAX_TOKENS)))
    else:
        max_tokens = int(os.getenv('SEO_ONPAGE_MAX_TOKENS', str(ONPAGE_WRITER_MAX_TOKENS)))
    return get_chat_model(tier, max_tokens=max_tokens, label=label,
                          temperature=temperature, reasoning_effort=effort)


def model_with_json_schema_output(model, schema, name):
    """Structured output (JSON schema) when the model layer supports it; otherwise the raw model + brace parsing."""
    if not schema:
        return model
    try:
        from seo_agents.external_service_clients.openrouter_llm.prompt_cache_and_json_schema import with_json_schema
        return with_json_schema(model, schema, name=name) or model
    except Exception:  # noqa: BLE001
        return model


class ContentWriter(ValidatedSkillWriter):
    """Tool (model): write(skill, packet, validate, schema=None) -> (validated answer, meta).

    Prompt: shared/config/prompts/onpage/<skill>/SKILL.md; model tier: shared/config/llm_model_settings.py AGENT_MODELS['onpage.<skill>'].
    `model_factory(tier, label[, temperature])` returns a LangChain chat model. The attempt/repair loop is
    external_service_clients/openrouter_llm/validated_skill_writer.py; this class adds JSON-schema output and the length-cap repair turn."""

    label_prefix = 'onpage'
    attempts_env = 'SEO_ONPAGE_ATTEMPTS'

    def __init__(self, model_factory=None, tier=None, attempts=None):
        super().__init__(model_factory or create_onpage_chat_model, tier, attempts)

    def load_skill(self, name):
        return load_onpage_skill_prompt(name)

    def skill_ladder(self, name):
        return onpage_skill_tier_ladder(name)

    def failure(self, skill, errors):
        return WriterFailed(skill, errors)

    def prepare_model(self, model, schema, skill):
        return model_with_json_schema_output(model, schema, skill)

    def is_repairable(self, error):
        # Validation errors and a length-capped answer get a repair turn.
        return super().is_repairable(error) or 'LengthFinishReason' in type(error).__name__

    def feedback_for(self, error):
        if 'LengthFinishReason' in type(error).__name__:
            return ('Your answer hit the output token limit (too long or repeating). Write the JSON object once, '
                    'compactly, within the word limits; do not repeat sections.')
        return super().feedback_for(error)
