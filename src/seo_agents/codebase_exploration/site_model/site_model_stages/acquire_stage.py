"""AcquireStage (graph node 'acquire'): snapshot, framework fingerprint, element index and routes of the repository.

For a stack no framework route adapter recognises, the run's LlmGapResolver learns a route adapter.
The tools are imported on use, which keeps importing the graph light.
"""

from __future__ import annotations

import json

from seo_agents.shared.exploration_contract.exploration_signals import ExplorationSignals
from seo_agents.shared.workflow_support.step_logger import log, progress


class AcquireStage:
    """Stage A: snapshot, framework fingerprint, element index, routes (learned adapter for unknown stacks).

    Tools: RepositorySnapshotTool, FrameworkDetector, ElementIndexBuilder, RouteDiscoveryTool (only when exploration
    handed over no routes), FrameworkRouteAdapters."""

    def __init__(self, gap_resolver):
        """gap_resolver: the run's LlmGapResolver (learns a route adapter for an unrecognised stack)."""
        self.gap_resolver = gap_resolver

    def __call__(self, state):
        from seo_agents.codebase_exploration.source_code_analysis.repository_snapshot.framework_detection import FrameworkDetector
        from seo_agents.codebase_exploration.source_code_analysis.repository_snapshot.repository_snapshot import RepositorySnapshotTool
        from seo_agents.codebase_exploration.source_code_analysis.route_discovery.framework_route_adapters.framework_route_adapter_factory import FrameworkRouteAdapters
        from seo_agents.codebase_exploration.source_code_analysis.source_parsing.element_index.element_index_builder import ElementIndexBuilder
        config = state['config']
        with progress('site graph: acquire (snapshot, fingerprint, element index)'):
            snapshot = state.get('snapshot') or RepositorySnapshotTool().capture(config['root'])
            fingerprint = FrameworkDetector().detect(snapshot)
            index = ElementIndexBuilder().build(snapshot)
        log('framework: ' + json.dumps({k: fingerprint[k] for k in ('primary', 'version', 'router', 'renderer')}))
        routes = self.routes_for_site_model(config, snapshot)
        learned, limitations = [], list(snapshot.get('limitations', []))
        if config['gap_workers'] and not FrameworkRouteAdapters().routes(snapshot['files'], fingerprint)[0]:
            with progress('site graph: learn route adapter for unrecognised framework'):
                rules, origin = self.gap_resolver.learn_route_adapter(snapshot, fingerprint)
            learned = self.gap_resolver.apply_learned_rules(snapshot['files'], rules)
            if learned:
                limitations.append(f'Routes for this unrecognised stack come from a learned adapter ({origin}); verify them.')
        return {'snapshot': snapshot, 'fingerprint': fingerprint, 'index': index, 'routes': routes, 'learned': learned,
                'limitations': limitations}

    @staticmethod
    def routes_for_site_model(config, snapshot):
        """The route collector's result the site model starts from: the one exploration handed over in its signals
        (ExplorationSignals.routes()); without it (explore_site called on its own) RouteDiscoveryTool runs here over a
        new SourceIndex of the snapshot. None when that discovery fails too."""
        routes = ExplorationSignals(config.get('exploration_signals')).routes()
        if routes is not None:
            return routes
        log('routes: none handed over by exploration; discovering them for the site model')
        try:
            from seo_agents.codebase_exploration.source_code_analysis.route_discovery.signal_profile_route_discovery import RouteDiscoveryTool
            from seo_agents.codebase_exploration.source_code_analysis.repository_snapshot.source_index import SourceIndex
            return RouteDiscoveryTool().discover(SourceIndex(snapshot))
        except Exception as error:  # noqa: BLE001 - the generic routes skill is only a fallback
            log('routes skill unavailable: ' + type(error).__name__)
            return None
