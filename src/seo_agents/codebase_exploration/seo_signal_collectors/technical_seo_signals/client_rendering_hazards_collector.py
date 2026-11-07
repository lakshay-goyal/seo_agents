"""Client-rendering hazards (any JS framework): effect fetches, runtime head, hash routing, JS-only navigation."""

from seo_agents.codebase_exploration.source_code_analysis.signal_profiles.signal_profile_runner import run_signal_profile
from seo_agents.codebase_exploration.seo_signal_collectors.base_seo_signal_collector import BaseSeoSignalCollector


def diagnose_client_rendering(index):
    return run_signal_profile(index, 'client-diagnostics')


class ClientRenderingHazardsCollector(BaseSeoSignalCollector):
    """Collector: Client-rendering hazards (any JS framework): effect fetches, runtime head, hash routing, JS-only navigation."""

    name = 'client_diagnostics'
    seo_category = 'technical'
    description = 'Client-rendering hazards (any JS framework): effect fetches, runtime head, hash routing, JS-only navigation.'
    signal_profile = 'client-diagnostics'
    requires = ()

    def run(self, index, results):
        return diagnose_client_rendering(index)
