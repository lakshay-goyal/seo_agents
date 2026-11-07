"""Creates the 21 SEO checks of the optimization stage, grouped by category, in the order the workflow runs them.

One LangGraph node per check (see seo_optimization_workflow.py). Four checks call a model (intent, page_plan,
media_links, advice); the rest are deterministic.

To add a check: write the class (subclass of BaseSeoCheck with name / skill / seo_category), add it to its category
tuple below, and put its `name` in CHECK_RUN_ORDER before 'qa'. QaConsolidationCheck must stay last: it consolidates every
earlier check generically. A check whose `depends_on` checks did not finish for a page is skipped for that page, so a
check must run after the checks it depends on.
"""

from __future__ import annotations

from seo_agents.seo_optimization.on_page_seo_checks.content_quality_check import ContentQualityCheck
from seo_agents.seo_optimization.on_page_seo_checks.eeat_advice_check import EeatAdviceCheck
from seo_agents.seo_optimization.on_page_seo_checks.head_hygiene_check import HeadHygieneCheck
from seo_agents.seo_optimization.on_page_seo_checks.heading_structure_check import HeadingStructureCheck
from seo_agents.seo_optimization.on_page_seo_checks.image_alt_and_internal_links_check import ImageAltAndInternalLinksCheck
from seo_agents.seo_optimization.on_page_seo_checks.keyword_placement_check import KeywordPlacementCheck
from seo_agents.seo_optimization.on_page_seo_checks.link_accessibility_check import LinkAccessibilityCheck
from seo_agents.seo_optimization.on_page_seo_checks.page_plan_check import PagePlanCheck
from seo_agents.seo_optimization.on_page_seo_checks.search_intent_check import SearchIntentCheck
from seo_agents.seo_optimization.on_page_seo_checks.social_meta_check import SocialMetaCheck
from seo_agents.seo_optimization.quality_assurance_checks.fact_check_freshness_check import FactCheckFreshnessCheck
from seo_agents.seo_optimization.quality_assurance_checks.qa_consolidation_check import QaConsolidationCheck
from seo_agents.seo_optimization.technical_seo_checks.crawlability_check import CrawlabilityCheck
from seo_agents.seo_optimization.technical_seo_checks.hreflang_i18n_check import HreflangI18nCheck
from seo_agents.seo_optimization.technical_seo_checks.indexability_check import IndexabilityCheck
from seo_agents.seo_optimization.technical_seo_checks.link_hygiene_check import LinkHygieneCheck
from seo_agents.seo_optimization.technical_seo_checks.media_technical_check import MediaTechnicalCheck
from seo_agents.seo_optimization.technical_seo_checks.page_technical_basics_check import PageTechnicalBasicsCheck
from seo_agents.seo_optimization.technical_seo_checks.performance_check import PerformanceCheck
from seo_agents.seo_optimization.technical_seo_checks.security_check import SecurityCheck
from seo_agents.seo_optimization.technical_seo_checks.structured_data_check import StructuredDataCheck

# ---------------------------------------------------------------- registry, grouped by category
ON_PAGE_CHECKS = (                 # content and HTML a writer edits on the page
    SearchIntentCheck,             # model (small)
    KeywordPlacementCheck,
    PagePlanCheck,                 # model (mid)
    ImageAltAndInternalLinksCheck, # model (small)
    EeatAdviceCheck,               # model (small, optional: SEO_ONPAGE_ADVICE=0)
    LinkAccessibilityCheck,
    SocialMetaCheck,
    HeadHygieneCheck,              # current title/description/meta hygiene
    HeadingStructureCheck,         # H1 count/visibility, hierarchy
    ContentQualityCheck,           # thin / near-duplicate / readability / placeholder copy
)
TECHNICAL_CHECKS = (               # how search engines fetch, render, index and trust the page
    MediaTechnicalCheck,
    PageTechnicalBasicsCheck,
    StructuredDataCheck,
    LinkHygieneCheck,              # rel, redirects, mixed/insecure, orphans, depth
    IndexabilityCheck,             # robots directives, canonical edge cases, robots.txt, redirect chains
    HreflangI18nCheck,             # hreflang + html lang validity
    SecurityCheck,                 # HTTPS, HSTS, security headers, mixed content
    PerformanceCheck,              # Core Web Vitals, Lighthouse opportunities, compression/cache
    CrawlabilityCheck,             # robots.txt rules, sitemap, host redirects, crawl errors, favicon, 404, pagination
)
QUALITY_ASSURANCE_CHECKS = (       # checks of the proposals the earlier checks generated
    FactCheckFreshnessCheck,
    QaConsolidationCheck,          # scope gate, dedup, the before/after checklist
)
CHECK_CLASSES_BY_CATEGORY = {
    'on_page': ON_PAGE_CHECKS,
    'technical': TECHNICAL_CHECKS,
    'quality_assurance': QUALITY_ASSURANCE_CHECKS,
}

# ---------------------------------------------------------------- run order (check `name` values)
CHECK_RUN_ORDER = (
    'intent',             # 1  on-page    SearchIntentCheck
    'keyword_plan',       # 2  on-page    KeywordPlacementCheck
    'page_plan',          # 3  on-page    PagePlanCheck
    'media_links',        # 4  on-page    ImageAltAndInternalLinksCheck
    'advice',             # 5  on-page    EeatAdviceCheck
    'media_technical',    # 6  technical  MediaTechnicalCheck
    'accessibility',      # 7  on-page    LinkAccessibilityCheck
    'technical',          # 8  technical  PageTechnicalBasicsCheck
    'structured_data',    # 9  technical  StructuredDataCheck
    'social_meta',        # 10 on-page    SocialMetaCheck
    'fact_check',         # 11 QA         FactCheckFreshnessCheck
    'head_hygiene',       # 12 on-page    HeadHygieneCheck
    'heading_structure',  # 13 on-page    HeadingStructureCheck
    'content_quality',    # 14 on-page    ContentQualityCheck
    'link_hygiene',       # 15 technical  LinkHygieneCheck
    'indexability',       # 16 technical  IndexabilityCheck
    'hreflang_i18n',      # 17 technical  HreflangI18nCheck
    'security',           # 18 technical  SecurityCheck
    'performance',        # 19 technical  PerformanceCheck
    'crawlability',       # 20 technical  CrawlabilityCheck
    'qa',                 # 21 QA         QaConsolidationCheck (must stay last: consolidates every check above)
)


class SeoCheckFactory:
    """Factory: check name -> a new check instance; create_all_in_run_order() -> every check, in CHECK_RUN_ORDER."""

    def __init__(self, classes_by_category=None, run_order=CHECK_RUN_ORDER):
        self.classes_by_category = classes_by_category or CHECK_CLASSES_BY_CATEGORY
        self.run_order = tuple(run_order)
        self.classes_by_name = {}
        for category, classes in self.classes_by_category.items():
            for check_class in classes:
                if check_class.seo_category != category:
                    raise ValueError(f'{check_class.__name__}.seo_category is {check_class.seo_category!r}, '
                                     f'but it is registered under {category!r}')
                self.classes_by_name[check_class.name] = check_class
        if sorted(self.run_order) != sorted(self.classes_by_name):
            raise ValueError('CHECK_RUN_ORDER must list every registered check name exactly once')

    def create(self, name):
        """One new check instance by its `name` (e.g. 'intent', 'technical', 'qa')."""
        return self.classes_by_name[name]()

    def create_category(self, category):
        """New instances of one category's checks ('on_page' | 'technical' | 'quality_assurance'), in run order."""
        return tuple(self.create(name) for name in self.run_order
                     if self.classes_by_name[name].seo_category == category)

    def check_classes_in_run_order(self):
        """The registered check classes in run order (no instances; for reading name / uses_model)."""
        return tuple(self.classes_by_name[name] for name in self.run_order)

    def create_all_in_run_order(self):
        """Every check, in the order the workflow runs them (later checks read earlier results)."""
        return tuple(self.create(name) for name in self.run_order)
