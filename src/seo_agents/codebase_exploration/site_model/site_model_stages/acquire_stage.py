"""AcquireStage (graph node 'acquire'): snapshot, framework fingerprint, element index and routes of the repository.

For a stack no framework route adapter recognises, the shared LlmGapResolver learns a route adapter.
"""

from __future__ import annotations

import json

from seo_agents.shared.workflow_support.step_logger import log, progress


class AcquireStage:
    """Stage A: snapshot, framework fingerprint, element index, routes (learned adapter for unknown stacks)."""

    name = 'acquire'

    def __init__(self, gap_resolver, snapshot_tool=None, framework_detector=None, element_index_builder=None,
                 route_discovery_tool=None, route_adapters=None):
        """gap_resolver learns a route adapter for an unknown stack. The deterministic tools default to
        RepositorySnapshotTool, FrameworkDetector, ElementIndexBuilder, RouteDiscoveryTool and FrameworkRouteAdapters;
        a default is imported and created on each use (the properties below), which keeps the graph import light."""
        self.gap_resolver = gap_resolver
        self._snapshot_tool = snapshot_tool
        self._framework_detector = framework_detector
        self._element_index_builder = element_index_builder
        self._route_discovery_tool = route_discovery_tool
        self._route_adapters = route_adapters

    @property
    def snapshot_tool(self):
        """The injected snapshot tool, else a new RepositorySnapshotTool."""
        if self._snapshot_tool is not None:
            return self._snapshot_tool
        from seo_agents.codebase_exploration.source_code_analysis.repository_snapshot.repository_snapshot import RepositorySnapshotTool
        return RepositorySnapshotTool()

    @property
    def framework_detector(self):
        """The injected framework detector, else a new FrameworkDetector."""
        if self._framework_detector is not None:
            return self._framework_detector
        from seo_agents.codebase_exploration.source_code_analysis.repository_snapshot.framework_detection import FrameworkDetector
        return FrameworkDetector()

    @property
    def element_index_builder(self):
        """The injected element-index builder, else a new ElementIndexBuilder."""
        if self._element_index_builder is not None:
            return self._element_index_builder
        from seo_agents.codebase_exploration.source_code_analysis.source_parsing.element_index.element_index_builder import ElementIndexBuilder
        return ElementIndexBuilder()

    @property
    def route_discovery_tool(self):
        """The injected generic route-discovery tool, else a new RouteDiscoveryTool."""
        if self._route_discovery_tool is not None:
            return self._route_discovery_tool
        from seo_agents.codebase_exploration.source_code_analysis.route_discovery.signal_profile_route_discovery import RouteDiscoveryTool
        return RouteDiscoveryTool()

    @property
    def route_adapters(self):
        """The injected framework route adapters, else a new FrameworkRouteAdapters."""
        if self._route_adapters is not None:
            return self._route_adapters
        from seo_agents.codebase_exploration.source_code_analysis.route_discovery.framework_route_adapters.framework_route_adapter_factory import FrameworkRouteAdapters
        return FrameworkRouteAdapters()

    def __call__(self, state):
        config = state['config']
        with progress('site graph: acquire (snapshot, fingerprint, element index)'):
            snapshot = state.get('snapshot') or self.snapshot_tool.capture(config['root'])
            fingerprint = self.framework_detector.detect(snapshot)
            index = self.element_index_builder.build(snapshot)
        log('framework: ' + json.dumps({k: fingerprint[k] for k in ('primary', 'version', 'router', 'renderer')}))
        routes = (config.get('deterministic') or {}).get('routes')
        if routes is None:
            try:
                route_discovery_tool = self.route_discovery_tool
                from seo_agents.codebase_exploration.source_code_analysis.repository_snapshot.source_index import SourceIndex
                routes = route_discovery_tool.discover(SourceIndex(snapshot))
            except Exception as error:  # noqa: BLE001 - the generic routes skill is only a fallback
                log('routes skill unavailable: ' + type(error).__name__)
        learned, limitations = [], list(snapshot.get('limitations', []))
        if config['gap_workers'] and not self.route_adapters.routes(snapshot['files'], fingerprint)[0]:
            with progress('site graph: learn route adapter for unrecognised framework'):
                rules, origin = self.gap_resolver.learn_route_adapter(snapshot, fingerprint)
            learned = self.gap_resolver.apply_learned_rules(snapshot['files'], rules)
            if learned:
                limitations.append(f'Routes for this unrecognised stack come from a learned adapter ({origin}); verify them.')
        return {'snapshot': snapshot, 'fingerprint': fingerprint, 'index': index, 'routes': routes, 'learned': learned,
                'limitations': limitations}
