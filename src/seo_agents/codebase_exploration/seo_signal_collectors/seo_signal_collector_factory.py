"""Creates the 17 deterministic SEO signal collectors, in the exact order the exploration workflow runs them.

Two readable tables live here, and they are the only place to edit when a collector is added (Open/Closed):

    COLLECTOR_CLASSES_BY_SEO_CATEGORY  which collector belongs to which SEO category (site inventory, on-page,
                                       technical, off-page) - the same grouping as the folders next to this file
    COLLECTOR_RUN_ORDER                the `name` keys in execution order. Order matters: a collector reads the
                                       results of the collectors listed before it (its `requires`).

`SeoSignalCollectorFactory().create_all_in_run_order()` returns fresh instances in COLLECTOR_RUN_ORDER and refuses to start
if a collector would run before one of the collectors it requires.
"""

from __future__ import annotations

from seo_agents.codebase_exploration.seo_signal_collectors.off_page_seo_signals.brand_entity_signals_collector import BrandEntitySignalsCollector
from seo_agents.codebase_exploration.seo_signal_collectors.off_page_seo_signals.local_business_presence_collector import LocalBusinessPresenceCollector
from seo_agents.codebase_exploration.seo_signal_collectors.off_page_seo_signals.shareability_link_assets_collector import ShareabilityLinkAssetsCollector
from seo_agents.codebase_exploration.seo_signal_collectors.on_page_seo_signals.page_inventory_collector import PageInventoryCollector
from seo_agents.codebase_exploration.seo_signal_collectors.on_page_seo_signals.source_keyword_candidates_collector import SourceKeywordCandidatesCollector
from seo_agents.codebase_exploration.seo_signal_collectors.on_page_seo_signals.structured_data_collector import StructuredDataCollector
from seo_agents.codebase_exploration.seo_signal_collectors.site_inventory_signals.project_profile_collector import ProjectProfileCollector
from seo_agents.codebase_exploration.seo_signal_collectors.site_inventory_signals.route_collector import RouteCollector
from seo_agents.codebase_exploration.seo_signal_collectors.technical_seo_signals.ai_search_readiness_collector import AiSearchReadinessCollector
from seo_agents.codebase_exploration.seo_signal_collectors.technical_seo_signals.canonicals_redirects_collector import CanonicalsRedirectsCollector
from seo_agents.codebase_exploration.seo_signal_collectors.technical_seo_signals.client_rendering_hazards_collector import ClientRenderingHazardsCollector
from seo_agents.codebase_exploration.seo_signal_collectors.technical_seo_signals.hreflang_i18n_collector import HreflangI18nCollector
from seo_agents.codebase_exploration.seo_signal_collectors.technical_seo_signals.https_security_headers_collector import HttpsSecurityHeadersCollector
from seo_agents.codebase_exploration.seo_signal_collectors.technical_seo_signals.mobile_parity_collector import MobileParityCollector
from seo_agents.codebase_exploration.seo_signal_collectors.technical_seo_signals.performance_assets_collector import PerformanceAssetsCollector
from seo_agents.codebase_exploration.seo_signal_collectors.technical_seo_signals.rendering_strategy_collector import RenderingStrategyCollector
from seo_agents.codebase_exploration.seo_signal_collectors.technical_seo_signals.sitemap_robots_collector import SitemapRobotsCollector

# Every collector class, grouped by the SEO category it gathers evidence for (mirrors the sub-folders).
COLLECTOR_CLASSES_BY_SEO_CATEGORY = {
    # What the site is made of: stack, dependencies, hosting config, and every URL pattern.
    'site_inventory': (
        ProjectProfileCollector,            # 'code_exploration'
        RouteCollector,                     # 'routes'
    ),
    # What is written on each page: tags, headings, copy, links, media, keyword candidates, JSON-LD.
    'on_page': (
        PageInventoryCollector,             # 'page_inventory'
        SourceKeywordCandidatesCollector,   # 'keywords'
        StructuredDataCollector,            # 'structured_data' (the single Schema.org @type source)
    ),
    # Whether search engines can crawl, render, index and load it fast: crawl rules, rendering, speed, security.
    'technical': (
        SitemapRobotsCollector,             # 'sitemap_robots'
        CanonicalsRedirectsCollector,       # 'canonicals_redirects'
        ClientRenderingHazardsCollector,    # 'client_diagnostics'
        RenderingStrategyCollector,         # 'rendering_strategy'
        PerformanceAssetsCollector,         # 'performance_web_vitals'
        HttpsSecurityHeadersCollector,      # 'https_security_headers'
        MobileParityCollector,              # 'mobile_parity'
        HreflangI18nCollector,              # 'hreflang_i18n'
        AiSearchReadinessCollector,         # 'ai_search_readiness'
    ),
    # How the site presents itself beyond its own pages: shareability, brand entity, local business presence.
    'off_page': (
        ShareabilityLinkAssetsCollector,    # 'shareability_link_assets'
        BrandEntitySignalsCollector,        # 'brand_entity_signals'
        LocalBusinessPresenceCollector,     # 'local_business_presence'
    ),
}

# Execution order (collector `name` keys). A collector may only read results of collectors listed before it.
COLLECTOR_RUN_ORDER = (
    # Codebase structure: manifests/dependencies, routes, page inventory (tags, headings, text, links, media), keywords
    'code_exploration',
    'routes',
    'page_inventory',
    'keywords',
    # Crawl, rendering, Core Web Vitals, security, structured data, mobile and i18n
    'sitemap_robots',
    'canonicals_redirects',
    'client_diagnostics',
    'rendering_strategy',
    'performance_web_vitals',
    'https_security_headers',
    'structured_data',          # single @type source for the entity collectors below
    'mobile_parity',
    'hreflang_i18n',
    # Shareability, brand/entity, local business presence and AI-search readiness
    'shareability_link_assets',
    'brand_entity_signals',
    'local_business_presence',
    'ai_search_readiness',
)


class SeoSignalCollectorFactory:
    """Factory: builds SEO signal collectors by `name` key, or all of them in run order.

    collector_classes_by_seo_category / run_order can be replaced (for tests or a trimmed run); defaults are the
    module tables above.
    """

    def __init__(self, collector_classes_by_seo_category=None, run_order=None):
        self.collector_classes_by_seo_category = collector_classes_by_seo_category or COLLECTOR_CLASSES_BY_SEO_CATEGORY
        self.run_order = tuple(run_order or COLLECTOR_RUN_ORDER)

    def collector_classes_by_name(self):
        """{collector name key: collector class} across every SEO category."""
        return {collector_class.name: collector_class
                for collector_classes in self.collector_classes_by_seo_category.values()
                for collector_class in collector_classes}

    def create(self, name):
        """A fresh collector for one `name` key such as 'performance_web_vitals'."""
        return self.collector_classes_by_name()[name]()

    def create_all_in_run_order(self):
        """Fresh collectors in COLLECTOR_RUN_ORDER (a tuple); raises ValueError if a collector would run before its `requires`."""
        collectors = tuple(self.create(name) for name in self.run_order)
        check_requires_run_earlier(collectors)
        return collectors


def check_requires_run_earlier(collectors):
    """Raise ValueError if any collector reads (`requires`) a result that no earlier collector produced."""
    produced = set()
    for collector in collectors:
        missing = set(collector.requires) - produced
        if missing:
            raise ValueError(f'{collector!r} requires {sorted(missing)}, which must run before it')
        produced.add(collector.name)
