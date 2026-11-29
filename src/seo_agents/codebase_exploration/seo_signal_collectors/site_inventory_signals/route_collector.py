"""Every route (URL pattern -> entry template) from file conventions and router configs."""

from seo_agents.codebase_exploration.seo_signal_collectors.base_seo_signal_collector import BaseSeoSignalCollector
from seo_agents.codebase_exploration.source_code_analysis.route_discovery.signal_profile_route_discovery import RouteDiscoveryTool


class RouteCollector(BaseSeoSignalCollector):
    """Collector: Every route (URL pattern -> entry template) from file conventions and router configs."""

    name = 'routes'
    seo_category = 'site_inventory'
    description = 'Every route (URL pattern -> entry template) from file conventions and router configs.'
    signal_profile = 'routes'
    requires = ()

    def __init__(self, route_discovery_tool=None):
        self.route_discovery_tool = route_discovery_tool or RouteDiscoveryTool()

    def run(self, index, results):
        return self.route_discovery_tool.discover(index)
