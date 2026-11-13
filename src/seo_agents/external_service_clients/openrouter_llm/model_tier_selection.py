"""Tier -> model name, skill tier/ladder resolution and reasoning effort (tiers come from
`shared/config/llm_model_settings.py`, the model and effort settings from `utils/config.py`)."""

from __future__ import annotations

from seo_agents.shared.config.llm_model_settings import (DEFAULT_OPENROUTER_MODEL, REASONING_EFFORTS, TIER_MODEL_SETTING,
                                                         MODEL_TIERS, WEAK_REASONING_EFFORTS)
from seo_agents.shared.precondition_verifiers.environment_verifier import EnvironmentVerifier
from seo_agents.utils.config import setting_text


def model_for_tier(tier='default', *, allow_large=False):
    """Model name for a tier: its OPENROUTER_<TIER>_MODEL setting, else OPENROUTER_MODEL (utils/config.py)."""
    base = setting_text('OPENROUTER_MODEL')
    EnvironmentVerifier().verify_model_tier(tier, allow_large)
    if tier in TIER_MODEL_SETTING:
        model = setting_text(TIER_MODEL_SETTING[tier])
        return base if model is None else model
    return base


def tier_for_skill(meta, default='small'):
    """Tier declared by a skill's `tier` setting, if it is a runtime tier; else `default`."""
    tier = str((meta or {}).get('tier') or '').strip().lower()
    return tier if tier in MODEL_TIERS and tier != 'large' else default


def ladder_for_skill(meta, default=('small', 'small', 'mid')):
    """Escalation ladder from a `ladder` setting ('small,haiku,mid' or a tuple), else `default`.

    A skill that only declares `tier: X` starts at X and still escalates to mid after two failures.
    """
    raw = (meta or {}).get('ladder')
    if raw:
        items = raw if isinstance(raw, (list, tuple)) else str(raw).split(',')
        steps = [s.strip().lower() for s in items if s.strip().lower() in MODEL_TIERS and s.strip().lower() != 'large']
        if steps:
            return steps
    tier = tier_for_skill(meta, default[0])
    if tier == 'mid':
        return ['mid', 'mid']
    return [tier, tier, 'mid']


def reasoning_effort_for(tier, model, *, explicit=None, escalation=False):
    """Explicit > OPENROUTER_<TIER>_REASONING_EFFORT > global (never weakening mid/large/escalation) > default."""
    if explicit:
        effort = explicit
    else:
        per_tier = setting_text('OPENROUTER_' + (tier if tier in MODEL_TIERS else 'default').upper() + '_REASONING_EFFORT')
        global_effort = setting_text('OPENROUTER_REASONING_EFFORT')
        strong = tier in {'mid', 'large'} or escalation
        if per_tier:
            effort = per_tier
        elif global_effort and not (strong and global_effort in WEAK_REASONING_EFFORTS):
            effort = global_effort
        elif model == DEFAULT_OPENROUTER_MODEL or tier == 'small':
            # Flash can spend the whole cap on thinking; small-tier answers are short structured choices.
            effort = 'none'
        else:
            effort = 'default'
    EnvironmentVerifier().verify_reasoning_effort(effort, REASONING_EFFORTS)
    if escalation and (effort in WEAK_REASONING_EFFORTS or effort == 'default'):
        effort = 'low'  # an escalation must actually reason
    return effort
