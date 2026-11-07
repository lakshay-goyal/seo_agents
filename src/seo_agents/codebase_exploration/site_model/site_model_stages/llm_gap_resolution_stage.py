"""LlmGapResolutionStage (graph node 'gap_worker', one Send per gap task): the only stage that calls a model."""

from __future__ import annotations


class LlmGapResolutionStage:
    """Stage F (one per gap task, via Send): LlmGapResolver.solve. Node name 'gap_worker' is a registry key."""

    name = 'gap_worker'

    def __init__(self, gap_resolver):
        self.gap_resolver = gap_resolver

    def __call__(self, item):
        return {'resolutions': [(item['index'], self.gap_resolver.solve(item['task'], item['family']))]}
