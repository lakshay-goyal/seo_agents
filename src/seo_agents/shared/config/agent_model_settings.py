"""AgentModelSettings: the model settings of one agent (starting tier, escalation ladder, temperature, votes).

The table of every agent's settings is AGENT_MODELS in llm_model_settings.py.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class AgentModelSettings:
    """Model settings for one agent.

    tier         starting tier ('default', 'small', 'haiku', 'mid')
    ladder       tiers per validation attempt, e.g. ('small', 'haiku', 'mid'); None = (tier, tier, 'mid')
    temperature  sampling temperature (None = the caller's default, 0)
    votes        self-consistency votes on enum fields (gap-worker judgment tasks)
    """

    tier: str
    ladder: tuple | None = None
    temperature: float | None = None
    votes: int | None = None

    def as_skill_meta(self):
        """The same keys a SKILL.md frontmatter used to declare (`tier`, `ladder`, `temperature`, `votes`) as strings."""
        meta = {'tier': self.tier}
        if self.ladder:
            meta['ladder'] = ','.join(self.ladder)
        if self.temperature is not None:
            meta['temperature'] = str(self.temperature)
        if self.votes is not None:
            meta['votes'] = str(self.votes)
        return meta
