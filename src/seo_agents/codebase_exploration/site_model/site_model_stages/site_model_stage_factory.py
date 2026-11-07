"""SiteModelStageFactory: builds the eight site-model stages in graph run order around one shared LlmGapResolver."""

from __future__ import annotations

from seo_agents.codebase_exploration.llm_gap_resolution.llm_gap_resolver import LlmGapResolver
from seo_agents.codebase_exploration.site_model.site_model_stages.acquire_stage import AcquireStage
from seo_agents.codebase_exploration.site_model.site_model_stages.assemble_stage import AssembleStage
from seo_agents.codebase_exploration.site_model.site_model_stages.attribution_stage import AttributionStage
from seo_agents.codebase_exploration.site_model.site_model_stages.build_serve_stage import BuildServeStage
from seo_agents.codebase_exploration.site_model.site_model_stages.crawl_discovery_stage import CrawlDiscoveryStage
from seo_agents.codebase_exploration.site_model.site_model_stages.llm_gap_resolution_stage import LlmGapResolutionStage
from seo_agents.codebase_exploration.site_model.site_model_stages.measure_page_stage import MeasurePageStage
from seo_agents.codebase_exploration.site_model.site_model_stages.url_manifest_stage import UrlManifestStage


class SiteModelStageFactory:
    """Creates the site-model stages (one per LangGraph node), all sharing one LlmGapResolver.

    STAGES_IN_RUN_ORDER is the one place to add or reorder a stage. Each row is
    (stage class, True when the stage receives the shared LlmGapResolver in its constructor).
    The graph node name is each class's `name` attribute.

    stage_collaborators optionally injects tools into a stage's constructor, keyed by node name, e.g.
    {'acquire': {'snapshot_tool': my_tool}, 'attribute': {'source_lens': my_lens}}. A tool that is not given is
    left to the stage, which imports and creates its default on use (keeps the graph import light).
    """

    STAGES_IN_RUN_ORDER = (
        (AcquireStage, True),            # 'acquire'       tools: snapshot_tool, framework_detector, element_index_builder,
                                         #                        route_discovery_tool, route_adapters
        (BuildServeStage, False),        # 'build_serve'   tools: site_server, page_renderer, url_manifest_builder
        (UrlManifestStage, False),       # 'url_manifest'  tools: url_manifest_builder
        (MeasurePageStage, False),       # 'measure_page'  tools: page_renderer
        (CrawlDiscoveryStage, False),    # 'discover'
        (AttributionStage, True),        # 'attribute'     tools: url_manifest_builder, source_lens, value_attributor_class
        (LlmGapResolutionStage, True),   # 'gap_worker'
        (AssembleStage, True),           # 'assemble'      tools: exploration_writer
    )

    def __init__(self, gap_resolver=None, stage_collaborators=None):
        """gap_resolver: the LlmGapResolver every stage shares (a fresh one when none is given).
        stage_collaborators: {node name: {constructor keyword: tool}} passed to that stage (default: none)."""
        self.gap_resolver = gap_resolver or LlmGapResolver()
        self.stage_collaborators = stage_collaborators or {}

    def create(self, stage_name):
        """One stage by its graph node name (e.g. 'acquire', 'gap_worker')."""
        for stage_class, takes_gap_resolver in self.STAGES_IN_RUN_ORDER:
            if stage_class.name == stage_name:
                return self.build_stage(stage_class, takes_gap_resolver)
        raise KeyError(stage_name)

    def create_all_in_run_order(self):
        """Every stage in graph order, as a tuple."""
        return tuple(self.build_stage(stage_class, takes_gap_resolver)
                     for stage_class, takes_gap_resolver in self.STAGES_IN_RUN_ORDER)

    def build_stage(self, stage_class, takes_gap_resolver):
        """One stage: the shared gap resolver first (when it takes one), then its injected tools as keywords."""
        tools = self.stage_collaborators.get(stage_class.name, {})
        return stage_class(self.gap_resolver, **tools) if takes_gap_resolver else stage_class(**tools)
