"""Social cards, share buttons, feeds and linkable assets."""

from seo_agents.codebase_exploration.source_code_analysis.signal_profiles.signal_profile_runner import run_signal_profile
from seo_agents.codebase_exploration.seo_signal_collectors.base_seo_signal_collector import BaseSeoSignalCollector


def analyze_shareability_link_assets(index):
    return run_signal_profile(index, 'shareability-link-assets')


class ShareabilityLinkAssetsCollector(BaseSeoSignalCollector):
    """Collector: Social cards, share buttons, feeds and linkable assets."""

    name = 'shareability_link_assets'
    seo_category = 'off_page'
    description = 'Social cards, share buttons, feeds and linkable assets.'
    signal_profile = 'shareability-link-assets'
    requires = ()

    def run(self, index, results):
        return analyze_shareability_link_assets(index)
