"""Test-suite defaults: a test never logs a real agent run and never talks to Langfuse.

Several tests call a stage command line (`main([...])`). Those commands start AgentRunObservability, which would
create a run folder, wrap every tool class and, when the developer's `.env` holds Langfuse keys, send one
`auth_check` request to the Langfuse server. The two switches below turn that off for the whole suite. They are set
before `seo_agents` is imported (its `__init__` loads `.env`, and python-dotenv never overrides a variable that is
already set).

Tests of the run log and of the Langfuse adapter are not affected: they build their settings, loggers and sinks
explicitly (or patch os.environ themselves) instead of reading these two variables.
"""

import os

os.environ['SEO_OBSERVABILITY'] = '0'
os.environ['SEO_LANGFUSE'] = '0'
