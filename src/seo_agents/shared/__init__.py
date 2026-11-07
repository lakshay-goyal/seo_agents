"""Shared bottom layers used by every stage (they never import a stage package).

Folders, in reading order:
    config/                  hand-tuned settings: models per agent, tools per agent, prompts, signal profiles
    errors/                  exception types, exit codes and the shared error-handling helpers
    precondition_verifiers/  GitHub, environment and input checks run before the work starts
    workflow_support/        step logger, LangGraph state reducers, ordered rule chain helper
"""
