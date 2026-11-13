"""The exploration data contract (shared/exploration_contract/): the page field record written by exploration and read
back by the later stages, its shard FACT translation, and the exploration signals handed to the site model."""

from contextlib import redirect_stdout
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from seo_agents.codebase_exploration.exploration_report_writers.exploration_shards.shard_json_formatting import route_id
from seo_agents.codebase_exploration.exploration_report_writers.exploration_writer import write_exploration
from seo_agents.codebase_exploration.exploration_report_writers.site_model_writer import write_model
from seo_agents.codebase_exploration.llm_gap_resolution.gap_answer_validation import GAP_ANSWER_EDIT_KINDS
from seo_agents.codebase_exploration.seo_signal_collectors.seo_signal_collector_factory import SeoSignalCollectorFactory
from seo_agents.codebase_exploration.site_model.site_model_settings import resolve_site_model_settings
from seo_agents.codebase_exploration.site_model.site_model_stages.acquire_stage import AcquireStage
from seo_agents.codebase_exploration.source_code_analysis.route_discovery import signal_profile_route_discovery
from seo_agents.exploration_report_reader.exploration_reports_loader import load_reports
from seo_agents.exploration_report_reader.page_context_builder import PageContextBuilder
from seo_agents.seo_optimization.change_proposals import change_operations
from seo_agents.seo_optimization.seo_check_framework.page_context import PageContext
from seo_agents.shared.exploration_contract import exploration_signals, page_field_record
from seo_agents.shared.exploration_contract.exploration_signals import ExplorationSignals, SiteSignalSummary
from seo_agents.shared.exploration_contract.page_field_record import (EDIT_KIND_CMS, EDIT_KIND_JSON, EDIT_KIND_LITERAL,
                                                                       FIELD_METHOD_RAW_HTML, FIELD_METHOD_RENDERED,
                                                                       FIELD_METHOD_SOURCE_LITERAL, field_record,
                                                                       platform_managed_edit_reference)

HOST = 'www.atlas.test'


def literal_edit(file, line, **details):
    return {'kind': EDIT_KIND_LITERAL, 'file': file, 'line': line, 'col': 4, 'verify': 'grounded', **details}


def site_model_with_one_page():
    """A site model of one page whose head and headings are field records built through page_field_record."""
    title = field_record('Atlas Maps | Lisbon', FIELD_METHOD_RENDERED, literal_edit('src/pages/index.html', 3), 0.973,
                         lens_agreement=True)
    description = field_record('Hand-drawn maps.', FIELD_METHOD_RAW_HTML,
                               platform_managed_edit_reference('shopify', 'layout/theme.liquid'), 0.35)
    og_image = field_record('https://www.atlas.test/og.png', FIELD_METHOD_SOURCE_LITERAL,
                            literal_edit('layout/theme.liquid', 9, attr='content'), 0.9)
    page = {'id': 'p_home', 'url': '/', 'route': '/', 'kind': 'page', 'template': 'src/pages/index.html',
            'instance_status': 'static', 'lens': 'rendered', 'head_scope': 'per-route', 'rendering': {'method': 'measured'},
            'head': {'title': title, 'description': description, 'canonical': field_record(), 'og': {'image': og_image},
                     'twitter': {}, 'hreflang': [], 'json_ld': []},
            'headings': [{'level': 1, 'text': 'Lisbon', 'section': 'main', 'method': FIELD_METHOD_RENDERED,
                          'confidence': 0.95, 'edit': literal_edit('src/pages/index.html', 12)},
                         {'level': 2, 'text': 'Edition 0', 'section': 'main', 'method': FIELD_METHOD_RENDERED,
                          'confidence': 0.9, 'edit': {'kind': EDIT_KIND_JSON, 'file': 'data/maps.json', 'line': 2,
                                                      'pointer': '/0/edition', 'verify': 'grounded'}}],
            'content': {'main_words': 3, 'blocks': [{'tag': 'p', 'text': 'Streets and parks.', 'section': 'main',
                                                     'edit': literal_edit('src/pages/index.html', 14)}]},
            'links': {'out': [], 'click_depth': 0, 'in_count': 0}, 'images': [], 'http': {'http_status': 200, 'headers': {}}}
    site = {'framework': {'primary': 'static-html'}, 'snapshot_sha256': 's', 'coverage': {'measured': 1, 'ledger': {}},
            'served': {'canonical_host': {'value': 'https://' + HOST, 'host': HOST}},
            'deterministic_signals': ExplorationSignals({
                'sitemap_robots': {'found_signals': ['robots'], 'gaps': [{'id': 'no-sitemap', 'label': 'No sitemap'}]},
                'canonicals_redirects': {'found_signals': [], 'gaps': [], 'redirect_rules': [{'from': '/a', 'to': '/b'}]},
            }).site_summary()}
    index = {'pages': [{'id': 'p_home', 'url': '/', 'file': 'pages/p_home.json', 'title': 'Atlas Maps | Lisbon'}]}
    return {'index': index, 'site': site, 'pages': {'p_home': page}}


class FieldRecordRoundTripTests(unittest.TestCase):
    """A field record written by exploration (site model + shards) and read back by the report reader and step 5."""

    @classmethod
    def setUpClass(cls):
        cls.model = site_model_with_one_page()
        cls.temp = tempfile.TemporaryDirectory()
        reports_dir = Path(cls.temp.name) / 'seo_reports'
        with redirect_stdout(io.StringIO()):
            write_model(cls.model, reports_dir / 'site_model')
            write_exploration(cls.model, reports_dir / 'exploration')
        cls.reports_dir = reports_dir
        cls.reports = load_reports(reports_dir)
        cls.ctx = PageContext(PageContextBuilder().build(cls.reports, 'p_home', origin='https://' + HOST, run_date='2026-11-13'))

    @classmethod
    def tearDownClass(cls):
        cls.temp.cleanup()

    def test_site_model_file_keeps_the_field_record_as_written(self):
        written = self.model['pages']['p_home']['head']
        on_disk = json.loads((self.reports_dir / 'site_model' / 'pages' / 'p_home.json').read_text())['head']
        self.assertEqual(on_disk['title'], written['title'])
        self.assertEqual(on_disk['description']['edit'], {'kind': 'cms', 'platform': 'shopify', 'verify': 'heuristic',
                                                          'file': 'layout/theme.liquid'})
        self.assertEqual(list(on_disk['title'])[:4], ['value', 'method', 'edit', 'confidence'])

    def test_page_context_reads_values_and_edit_locations_back(self):
        self.assertEqual(self.ctx.head_field_value('title'), 'Atlas Maps | Lisbon')
        self.assertEqual(self.ctx['title'], 'Atlas Maps | Lisbon')
        self.assertEqual(self.ctx.head_field_value('description'), 'Hand-drawn maps.')
        self.assertIsNone(self.ctx.head_field_value('canonical'))
        self.assertEqual(page_field_record.field_value(self.ctx.social_tag_fields('og')['image']), 'https://www.atlas.test/og.png')
        target = self.ctx.head_field_change_target('title')
        self.assertEqual((target['file'], target['line'], target['confidence'], target['verified']),
                         ('src/pages/index.html', 3, 0.973, True))
        self.assertIsNone(self.ctx.head_field_change_target('canonical'))
        self.assertEqual(self.ctx.head_field_change_target('description')['scope'], 'data')   # cms: managed as data

    def test_data_driven_flags_come_from_the_edit_kind_vocabulary(self):
        records = {h['text']: h for h in self.ctx['heading_records']}
        self.assertFalse(records['Lisbon']['data_driven'])
        self.assertTrue(records['Edition 0']['data_driven'])        # json edit kind
        self.assertEqual(records['Lisbon']['method'], FIELD_METHOD_RENDERED)

    def test_shard_fact_is_the_translated_field_record(self):
        rid = route_id(self.model['pages']['p_home'])
        shard = json.loads((self.reports_dir / 'exploration' / 'pages' / (rid + '.json')).read_text())
        title = shard['head']['title']
        self.assertEqual((title['value'], title['method'], title['conf']), ('Atlas Maps | Lisbon', 'rendered@' + HOST, 0.97))
        self.assertEqual({k: title['edit'][k] for k in ('kind', 'file', 'line')}, {'kind': 'literal', 'file': 'src/pages/index.html', 'line': 3})
        description = shard['head']['description']
        self.assertEqual((description['method'], description['edit']['kind']), ('raw@' + HOST, 'platform'))
        self.assertIn('canonical', shard['absent'])

    def test_site_signal_summary_survives_the_files(self):
        summary = self.reports.site_signal_summary()
        self.assertEqual(summary.gap_codes_by_collector(), {'sitemap_robots': ['no-sitemap'], 'canonicals_redirects': []})
        self.assertEqual(self.ctx.exploration_gap_codes(exploration_signals.SITEMAP_ROBOTS_COLLECTOR), ['no-sitemap'])
        self.assertEqual(self.ctx.exploration_gap_codes(exploration_signals.AI_SEARCH_READINESS_COLLECTOR), [])
        self.assertEqual(summary.redirects(), [{'from': '/a', 'to': '/b'}])


class FieldRecordVocabularyTests(unittest.TestCase):

    def test_empty_field_record(self):
        self.assertEqual(field_record(), {'value': None, 'method': 'none', 'edit': None, 'confidence': 0.0})

    def test_readers_accept_records_bare_values_and_missing_fields(self):
        record = field_record('x', FIELD_METHOD_RENDERED, literal_edit('a.html', 1), 0.5)
        self.assertEqual(page_field_record.field_value(record), 'x')
        self.assertEqual(page_field_record.field_value('bare'), 'bare')
        self.assertIsNone(page_field_record.field_edit(field_record()))
        self.assertEqual(page_field_record.edit_kind(page_field_record.field_edit(record)), EDIT_KIND_LITERAL)
        self.assertIsNone(page_field_record.head_field_value({'head': None}, 'title'))
        self.assertEqual(page_field_record.social_tag_fields({'head': {'og': 'broken'}}, 'og'), {})

    def test_field_record_and_bare_edit_give_the_same_change_target(self):
        edit = literal_edit('a.html', 7)
        record = field_record('x', FIELD_METHOD_RENDERED, edit, 0.9)
        self.assertTrue(page_field_record.is_field_record(record))
        self.assertFalse(page_field_record.is_field_record(edit))
        self.assertEqual(change_operations.target_of(record)['key'], change_operations.target_of(edit)['key'])
        self.assertEqual(change_operations.target_of(record)['confidence'], 0.9)

    def test_edit_reference_of_a_field_or_its_insertion_point(self):
        record = field_record('x', FIELD_METHOD_RENDERED, literal_edit('a.html', 7), 0.9, lens_agreement=True)
        self.assertEqual(page_field_record.field_edit_reference(record)['lens_agreement'], True)
        insertion = {'kind': 'add', 'file': 'a.html', 'line': 2}
        self.assertEqual(page_field_record.field_edit_reference(field_record(), insertion),
                         {'edit': insertion, 'method': 'add', 'confidence': None})
        self.assertIsNone(page_field_record.field_edit_reference(field_record()))

    def test_edit_kind_sets_are_nested_and_cover_the_shard_kinds(self):
        self.assertLess(page_field_record.DATA_FILE_EDIT_KINDS, page_field_record.DATA_OR_TRANSLATION_EDIT_KINDS)
        self.assertLess(page_field_record.DATA_OR_TRANSLATION_EDIT_KINDS, page_field_record.DATA_DRIVEN_EDIT_KINDS)
        self.assertLess(page_field_record.DATA_DRIVEN_EDIT_KINDS, set(page_field_record.SITE_MODEL_EDIT_KINDS))
        self.assertEqual({page_field_record.shard_edit_kind(k) for k in page_field_record.SITE_MODEL_EDIT_KINDS},
                         set(page_field_record.SHARD_EDIT_KINDS))

    def test_gap_answer_kinds_are_the_site_model_kinds_without_add_in_order(self):
        self.assertEqual(GAP_ANSWER_EDIT_KINDS, ['literal', 'prop', 'json', 'yaml', 'toml', 'markdown', 'i18n', 'computed', 'cms'])

    def test_shard_translation(self):
        edits = []
        shard_edit = lambda edit, candidates: edits.append(edit) or page_field_record.shard_edit_reference(edit)  # noqa: E731
        cms = platform_managed_edit_reference('wordpress', via='managed in the admin')
        fact = page_field_record.shard_fact(field_record('T', FIELD_METHOD_RAW_HTML, cms, 0.355), 'h', shard_edit)
        self.assertEqual(fact, {'value': 'T', 'method': 'raw@h', 'conf': 0.35,
                                'edit': {'kind': 'platform', 'via': 'managed in the admin', 'verify': 'heuristic'}})
        self.assertEqual(edits, [cms])
        self.assertEqual(page_field_record.shard_method(FIELD_METHOD_SOURCE_LITERAL, 'h'), 'source')
        self.assertEqual(page_field_record.shard_method('none', 'h'), 'none')
        self.assertEqual(page_field_record.shard_method('llm', 'h'), 'llm')
        self.assertIsNone(page_field_record.shard_fact(field_record(''), 'h', shard_edit))
        self.assertIsNone(page_field_record.shard_edit_reference({'file': 'a.html'}))


class ExplorationSignalsTests(unittest.TestCase):
    RESULTS = {
        'routes': {'routes': [{'route': '/'}]},
        'code_exploration': {'found_signals': [], 'gaps': [], 'deployment_config': {'file': 'vercel.json'}},
        'canonicals_redirects': {'found_signals': ['canonical'], 'gaps': [{'id': 'no-404', 'label': 'x'}],
                                 'redirect_rules': [{'from': '/old', 'to': '/new'}], 'signals': {'ignored': True}},
        'rendering_strategy': {'found_signals': [], 'gaps': [], 'csr_only': True, 'project_modes': ['csr'],
                               'route_modes': [{'route': '/', 'modes': ['CSR']}]},
        'brand_entity_signals': {'found_signals': [], 'gaps': [], 'same_as_urls': ['https://github.com/atlas']},
        'page_inventory': {'pages': []},
        'mobile_parity': 'not a dict',
    }

    def test_collector_names_are_registered_collector_names(self):
        registered = {collector.name for collector in SeoSignalCollectorFactory().create_all_in_run_order()}
        constants = {value for name, value in vars(exploration_signals).items() if name.endswith('_COLLECTOR')}
        self.assertLessEqual(constants, registered)
        self.assertLessEqual(set(exploration_signals.SITE_SUMMARY_COLLECTOR_NAMES), registered)

    def test_site_summary(self):
        summary = ExplorationSignals(self.RESULTS).site_summary()
        # SITE_SUMMARY_COLLECTOR_NAMES order; page_inventory is not summarised, a non-dict result is skipped
        self.assertEqual(list(summary), ['canonicals_redirects', 'brand_entity_signals', 'rendering_strategy', 'code_exploration'])
        self.assertEqual(summary['canonicals_redirects'], {'found_signals': ['canonical'], 'gaps': ['no-404'],
                                                           'redirect_rules': [{'from': '/old', 'to': '/new'}],
                                                           'redirects': [{'from': '/old', 'to': '/new'}]})

    def test_signals_the_site_model_reads(self):
        signals = ExplorationSignals(self.RESULTS)
        self.assertEqual(signals.routes(), {'routes': [{'route': '/'}]})
        self.assertEqual(signals.deployment_config(), {'file': 'vercel.json'})
        self.assertEqual(signals.same_as_urls(), ['https://github.com/atlas'])
        self.assertEqual(signals.large_assets(), [])
        self.assertIsNone(signals.result_of('mobile_parity'))
        self.assertIsNone(ExplorationSignals().routes())

    def test_site_signal_summary_reader(self):
        summary = SiteSignalSummary.from_site({'deterministic_signals': ExplorationSignals(self.RESULTS).site_summary()})
        self.assertEqual(summary.route_render_modes(), {'/': ['CSR']})
        self.assertTrue(summary.is_client_side_rendering_only())
        self.assertEqual(summary.rendering_overview(), {'project_modes': ['csr'], 'csr_only': True, 'interpretation': None})
        self.assertEqual(summary.deployment_config(), {'file': 'vercel.json'})
        self.assertEqual(summary.gap_codes_by_collector()['canonicals_redirects'], ['no-404'])
        self.assertEqual(SiteSignalSummary.from_site(None).gap_codes_by_collector(), {})

    def test_gap_codes(self):
        gaps = {'sitemap_robots': ['no-robots', None, 3], 'ai_search_readiness': None, 'mobile_parity': 'no-favicon'}
        self.assertEqual(exploration_signals.gap_codes(gaps, 'sitemap_robots'), ['no-robots'])
        self.assertIsNone(exploration_signals.reported_gap_codes(gaps, 'ai_search_readiness'))
        self.assertIsNone(exploration_signals.reported_gap_codes(gaps, 'hreflang_i18n'))
        self.assertEqual(exploration_signals.reported_gap_codes(gaps, 'mobile_parity'), [])
        self.assertEqual(exploration_signals.gap_codes(None, 'sitemap_robots'), [])

    def test_settings_keep_the_signals_as_plain_json(self):
        """The config travels in the site-model graph state, which a checkpointer serialises."""
        config = resolve_site_model_settings('.', deterministic=ExplorationSignals(self.RESULTS))
        self.assertIs(config['exploration_signals'], self.RESULTS)
        self.assertIsNone(resolve_site_model_settings('.')['exploration_signals'])


class RoutesHandOffTests(unittest.TestCase):
    """AcquireStage starts from the routes exploration handed over; only without them does it discover routes."""

    def test_handed_over_routes_are_used_without_rediscovery(self):
        routes = {'routes': [{'route': '/about'}]}
        with patch.object(signal_profile_route_discovery.RouteDiscoveryTool, 'discover') as discover:
            found = AcquireStage.routes_for_site_model({'exploration_signals': {'routes': routes}}, {'files': {}})
        self.assertIs(found, routes)
        discover.assert_not_called()

    def test_without_handed_over_routes_the_site_model_discovers_them(self):
        discovered = {'routes': [{'route': '/'}]}
        log = io.StringIO()
        with patch.object(signal_profile_route_discovery.RouteDiscoveryTool, 'discover', return_value=discovered) as discover, \
                redirect_stdout(log):
            found = AcquireStage.routes_for_site_model({'exploration_signals': None}, {'files': {'index.html': '<h1>x</h1>'}})
        self.assertIs(found, discovered)
        discover.assert_called_once()
        self.assertIn('none handed over by exploration', log.getvalue())

    def test_a_failing_discovery_gives_no_routes(self):
        with patch.object(signal_profile_route_discovery.RouteDiscoveryTool, 'discover', side_effect=RuntimeError('boom')), \
                redirect_stdout(io.StringIO()):
            self.assertIsNone(AcquireStage.routes_for_site_model({}, {'files': {}}))


if __name__ == '__main__':
    unittest.main()
