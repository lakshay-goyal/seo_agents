"""SiteModelStageFactory passes injected tools to the stages; a stage without an injected tool creates its default."""

import unittest

from seo_agents.codebase_exploration.site_model.site_model_stages.site_model_stage_factory import SiteModelStageFactory
from seo_agents.codebase_exploration.site_model.url_manifest import UrlManifestBuilder


class FakeManifestBuilder:
    def site_hosts(self, snapshot, site_url):
        return {'example.test'}

    def build(self, snapshot, fingerprint, **options):
        return [{'url': '/', 'instance_status': 'static'}], {'adapter': 'fake'}


class SiteModelStageInjectionTests(unittest.TestCase):
    def test_factory_passes_stage_collaborators_by_node_name(self):
        fake = FakeManifestBuilder()
        factory = SiteModelStageFactory(gap_resolver=object(), stage_collaborators={'url_manifest': {'url_manifest_builder': fake},
                                                                                    'attribute': {'url_manifest_builder': fake}})
        self.assertIs(factory.create('url_manifest').url_manifest_builder, fake)
        self.assertIs(factory.create('attribute').url_manifest_builder, fake)
        self.assertIsNone(factory.create('acquire')._snapshot_tool)  # not injected: default created on use

    def test_injected_tool_is_used_by_the_stage(self):
        stage = SiteModelStageFactory(gap_resolver=object(), stage_collaborators={
            'url_manifest': {'url_manifest_builder': FakeManifestBuilder()}}).create('url_manifest')
        result = stage({'snapshot': {}, 'fingerprint': {}, 'config': {'site_url': None, 'max_pages': 10}})
        self.assertEqual(result['pages'], [{'url': '/', 'instance_status': 'static'}])
        self.assertEqual(result['own_hosts'], ['example.test'])

    def test_default_tool_is_created_on_use(self):
        stage = SiteModelStageFactory(gap_resolver=object()).create('url_manifest')
        self.assertIsInstance(stage.url_manifest_builder, UrlManifestBuilder)


if __name__ == '__main__':
    unittest.main()
