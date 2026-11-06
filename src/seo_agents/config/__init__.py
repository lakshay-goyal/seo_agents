"""Configuration you tune by hand: system prompts, model choice per agent, and which tools each agent gets.

    config/models.py         model tier per agent (small / haiku / mid / large), token caps, reasoning effort
    config/tool_mapping.py   agent -> tools it is given (deterministic tools, LangChain tools, model calls)
    config/prompts/          every system prompt and skill text sent to a model
    config/signal_profiles/  regex signal profiles used by the deterministic agents (no model)
    config/framework_head_recipes.py  where each framework sets per-route head tags (shared by repo_analysis and site_reports)
    config/env_settings.py   typed env reader env_flag and .env loading for the stage CLIs
"""
