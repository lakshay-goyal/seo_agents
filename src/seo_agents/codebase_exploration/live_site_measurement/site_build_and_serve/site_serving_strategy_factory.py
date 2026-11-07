"""SiteServingStrategyFactory: the serving strategies in the order build_and_serve tries them (first answer wins)."""

from __future__ import annotations

from seo_agents.codebase_exploration.live_site_measurement.site_build_and_serve.site_serving_strategies import (BuildDisabledSourceOnlyStrategy, DeployedSiteUrlStrategy,
                                          InstallBuildAndPreviewStrategy, PrebuiltStaticFilesStrategy,
                                          ServerRuntimeSourceOnlyStrategy)


class SiteServingStrategyFactory:
    """Creates every serving strategy in preference order (one place to add or reorder a way of serving the site)."""

    STRATEGIES_IN_ORDER = (DeployedSiteUrlStrategy, ServerRuntimeSourceOnlyStrategy, PrebuiltStaticFilesStrategy,
                           BuildDisabledSourceOnlyStrategy, InstallBuildAndPreviewStrategy)

    @classmethod
    def create_all_in_order(cls):
        return [strategy_class() for strategy_class in cls.STRATEGIES_IN_ORDER]
