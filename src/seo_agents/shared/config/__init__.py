"""Configuration you tune by hand: system prompts, model choice per agent, and which tools each agent gets.

Files, in reading order:
    llm_model_settings.py          model tier per agent (small / haiku / mid / large), token caps, reasoning effort
    agent_model_settings.py        AgentModelSettings: one agent's tier, escalation ladder, temperature, votes
    agent_tool_registry.py         agent / stage -> the tool classes it is given (checked by tests/test_agent_tool_registry.py)
    prompts/                       every system prompt and skill text sent to a model (SKILL.md files + system_prompts.py)
    signal_profiles/               regex signal profiles used by the deterministic collectors (no model)
    framework_head_tag_recipes.py  where each framework sets per-route head tags (shared by codebase_exploration
                                   and exploration_report_reader)

Settings read from the environment (limits, switches, model names, base URLs) live in seo_agents/utils/config.py and
credentials in seo_agents/utils/env_config.py.
"""
