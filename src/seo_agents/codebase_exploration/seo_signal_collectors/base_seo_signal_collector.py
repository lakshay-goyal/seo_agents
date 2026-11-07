"""Base class for the 17 deterministic SEO signal collectors: each reads the source snapshot, never calls a model."""

from __future__ import annotations

from seo_agents.shared.config.agent_tool_registry import tools_for


class BaseSeoSignalCollector:
    """One deterministic evidence-gathering step over the shared repository snapshot.

    name            key of this collector's result in `run_seo_signal_collectors()` and in repo_context.json
                    (a data contract: never rename it)
    seo_category    'site_inventory', 'on_page', 'technical' or 'off_page' (the folder the collector lives in)
    description     one line: what the collector finds
    signal_profile  regex profile it applies (shared/config/signal_profiles/profiles/<signal_profile>.json), if any
    requires        names of earlier collectors whose results `run()` reads (the workflow runs collectors in order)
    tools           the tools this collector uses, from shared/config/agent_tool_registry.py
    """

    name = ''
    seo_category = ''
    description = ''
    signal_profile = None
    requires = ()

    @property
    def tools(self):
        return tools_for(self.name)

    def run(self, index, results):
        """Analyse `index` (a SourceIndex); `results` holds the outputs of earlier collectors by name."""
        raise NotImplementedError

    def __repr__(self):
        return type(self).__name__ + '(' + repr(self.name) + ')'
