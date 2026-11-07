"""SeoSignalCollectorFactory: run order, SEO-category registry and `requires` checks for the 17 collectors."""

import unittest

from seo_agents.codebase_exploration.seo_signal_collectors.seo_signal_collector_factory import (
    COLLECTOR_CLASSES_BY_SEO_CATEGORY, COLLECTOR_RUN_ORDER, SeoSignalCollectorFactory, check_requires_run_earlier)

EXPECTED_RUN_ORDER = (
    'code_exploration', 'routes', 'page_inventory', 'keywords', 'sitemap_robots', 'canonicals_redirects',
    'client_diagnostics', 'rendering_strategy', 'performance_web_vitals', 'https_security_headers', 'structured_data',
    'mobile_parity', 'hreflang_i18n', 'shareability_link_assets', 'brand_entity_signals', 'local_business_presence',
    'ai_search_readiness',
)
CATEGORY_FOLDERS = {'site_inventory': 'site_inventory_signals', 'on_page': 'on_page_seo_signals',
                    'technical': 'technical_seo_signals', 'off_page': 'off_page_seo_signals'}


class SeoSignalCollectorFactoryTests(unittest.TestCase):
    def test_creates_every_collector_in_the_fixed_run_order(self):
        collectors = SeoSignalCollectorFactory().create_all_in_run_order()
        self.assertEqual(tuple(c.name for c in collectors), EXPECTED_RUN_ORDER)
        self.assertEqual(COLLECTOR_RUN_ORDER, EXPECTED_RUN_ORDER)

    def test_registry_and_run_order_list_the_same_collectors_once(self):
        names = [cls.name for classes in COLLECTOR_CLASSES_BY_SEO_CATEGORY.values() for cls in classes]
        self.assertEqual(len(names), len(set(names)))
        self.assertEqual(sorted(names), sorted(COLLECTOR_RUN_ORDER))

    def test_collector_category_matches_registry_group_and_folder(self):
        for category, classes in COLLECTOR_CLASSES_BY_SEO_CATEGORY.items():
            for cls in classes:
                self.assertEqual(cls.seo_category, category, cls)
                self.assertIn('.' + CATEGORY_FOLDERS[category] + '.', cls.__module__, cls)
                self.assertTrue(cls.__name__.endswith('Collector'), cls)

    def test_create_by_name_returns_a_fresh_instance(self):
        factory = SeoSignalCollectorFactory()
        first, second = factory.create('performance_web_vitals'), factory.create('performance_web_vitals')
        self.assertEqual(type(first).__name__, 'PerformanceAssetsCollector')
        self.assertIsNot(first, second)

    def test_a_collector_scheduled_before_its_requirement_is_rejected(self):
        factory = SeoSignalCollectorFactory(run_order=('keywords', 'page_inventory', 'routes'))
        with self.assertRaises(ValueError):
            factory.create_all_in_run_order()
        check_requires_run_earlier(SeoSignalCollectorFactory().create_all_in_run_order())


if __name__ == '__main__':
    unittest.main()
