"""The deterministic on-page and technical checks, each through its public run(ctx, prior, writer) on a page context
built from small exploration fragments by the real PageContextBuilder (tests/page_context_fixtures.py)."""

import unittest

from seo_agents.seo_optimization.on_page_seo_checks.content_quality_check import ContentQualityCheck
from seo_agents.seo_optimization.on_page_seo_checks.head_hygiene_check import HeadHygieneCheck
from seo_agents.seo_optimization.on_page_seo_checks.heading_structure_check import HeadingStructureCheck
from seo_agents.seo_optimization.on_page_seo_checks.social_meta_check import SocialMetaCheck
from seo_agents.seo_optimization.technical_seo_checks.crawlability_check import CrawlabilityCheck
from seo_agents.seo_optimization.technical_seo_checks.hreflang_i18n_check import HreflangI18nCheck
from seo_agents.seo_optimization.technical_seo_checks.indexability_check import IndexabilityCheck
from seo_agents.seo_optimization.technical_seo_checks.link_hygiene_check import LinkHygieneCheck
from seo_agents.seo_optimization.technical_seo_checks.page_technical_basics_check import PageTechnicalBasicsCheck
from seo_agents.seo_optimization.technical_seo_checks.security_check import SecurityCheck

from page_context_fixtures import head_field, page_context, page_record

EDIT = {'kind': 'literal', 'file': 'src/pages/page.html', 'line': 20, 'verify': 'grounded'}
COPY = ('Acme builds project tracking software for small teams. Every project sits on one board with owners, due '
        'dates and comments.')


def run(check, ctx, prior=None):
    return check.run(ctx, prior if prior is not None else ctx.earlier_results, None)


def topics(result):
    return {a['topic'] for a in result['advice']}


def fields(result):
    return {c['field']: c for c in result['changes']}


class IndexabilityCheckTest(unittest.TestCase):
    def test_robots_none_is_reported_unless_the_url_is_noindexed_on_purpose(self):
        ranked = run(IndexabilityCheck(), page_context(page_record('/features', title='Features', head={'robots': head_field('none')})))
        self.assertTrue(ranked['data']['noindex'] and ranked['data']['nofollow'])
        self.assertIn('indexability.none', topics(ranked))
        thanks = run(IndexabilityCheck(), page_context(page_record('/thank-you', title='Thanks', head={'robots': head_field('noindex')})))
        self.assertTrue(thanks['data']['intentional_noindex'])
        self.assertNotIn('indexability.none', topics(thanks))

    def test_noindex_header_on_production_is_a_hosting_change(self):
        page = page_record('/features', title='Features', http={'http_status': 200, 'headers': {'x-robots-tag': 'noindex'}})
        result = run(IndexabilityCheck(), page_context(page))
        self.assertEqual([c['id'] for c in result['site_changes']], ['chg_x_robots_tag'])
        self.assertEqual(result['site_changes'][0]['op'], 'platform_config')


class CrawlabilityCheckTest(unittest.TestCase):
    SITE = {'served': {'robots_txt': {'value': 'present', 'body': 'User-agent: *\nDisallow: /\n'}}}

    def test_a_robots_txt_that_blocks_everything_is_a_site_change(self):
        owner = run(CrawlabilityCheck(), page_context(page_record('/', title='Home'), site=self.SITE, site_items_owner=True))
        self.assertTrue(owner['data']['robots_txt']['disallow_all'])
        self.assertEqual([c['id'] for c in owner['site_changes']], ['chg_robots_disallow_all'])
        self.assertEqual(owner['site_changes'][0]['check'], 'crawlability')
        self.assertIn('crawl.robots_sitemap', topics(owner))           # once-per-run advice on the owner page

    def test_site_wide_advice_is_reported_by_the_owner_page_only(self):
        other = run(CrawlabilityCheck(), page_context(page_record('/about', title='About'), site=self.SITE, site_items_owner=False))
        self.assertNotIn('crawl.robots_sitemap', topics(other))
        self.assertEqual([c['id'] for c in other['site_changes']], ['chg_robots_disallow_all'])


class PageTechnicalBasicsCheckTest(unittest.TestCase):
    def test_missing_canonical_lang_and_viewport_become_changes(self):
        page = page_record('/pricing', title='Pricing', head={'lang': {'value': None}, 'viewport': head_field(None),
                                                               'canonical': head_field(None),
                                                               'add_target': {**EDIT, 'kind': 'add', 'line': 4}})
        result = run(PageTechnicalBasicsCheck(), page_context(page))
        changes = fields(result)
        self.assertEqual(changes['technical.canonical']['value'], 'https://www.example.com/pricing')
        self.assertEqual(changes['technical.canonical']['op'], 'insert_node')
        self.assertEqual(changes['technical.viewport']['value'], 'width=device-width, initial-scale=1')
        self.assertEqual(changes['technical.lang']['status'], 'needs_input')   # <head> insertion point is not <html>
        self.assertEqual(result['data']['expected_canonical'], 'https://www.example.com/pricing')

    def test_a_noindexed_page_meant_to_rank_loses_noindex_and_a_shared_shell_needs_prerendering(self):
        page = page_record('/pricing', title='Pricing', head={'robots': head_field('noindex, max-snippet:-1')},
                           head_scope='shared-shell')
        result = run(PageTechnicalBasicsCheck(), page_context(page))
        self.assertEqual(fields(result)['technical.robots']['value'], 'index, follow, max-snippet:-1')
        self.assertIn('chg_prerender', [c['id'] for c in result['site_changes']])
        self.assertTrue(result['data']['csr_shell'])


class LinkHygieneCheckTest(unittest.TestCase):
    def test_internal_nofollow_is_removed_where_the_link_is_defined(self):
        page = page_record('/a', title='A', links=[{'href': '/pricing', 'anchor': 'Pricing', 'kind': 'internal',
                                                    'rel': 'nofollow', 'edit': EDIT}])
        result = run(LinkHygieneCheck(), page_context(page))
        rel = fields(result)['links.rel']
        self.assertEqual((rel['op'], rel['current'], rel['value']), ('remove', 'nofollow', None))

    def test_hash_routes_and_missing_main_links_are_advice(self):
        page = page_record('/a', title='A', paragraphs=[COPY],
                           links=[{'href': '#/settings', 'anchor': 'Settings', 'kind': 'fragment', 'in_main': False}])
        result = run(LinkHygieneCheck(), page_context(page))
        self.assertIn('links.hash_routes', topics(result))
        self.assertIn('links.no_internal', topics(result))
        self.assertEqual(result['data']['hash_routes'], 1)


class HeadHygieneCheckTest(unittest.TestCase):
    def test_placeholder_title_meta_keywords_and_duplicates(self):
        page = page_record('/', title='React App', description='Acme project tracking',
                           head={'keywords': head_field('crm, tasks')})
        other = page_record('/b', title='React App')
        result = run(HeadHygieneCheck(), page_context(page, other_pages=[other], site_items_owner=True))
        self.assertTrue({'head.title_placeholder', 'head.title_duplicate'} <= topics(result))
        self.assertEqual(fields(result)['head.meta_keywords']['op'], 'remove')
        self.assertTrue(result['data']['meta_keywords'])

    def test_title_findings_wait_for_the_page_plan_rewrite(self):
        page = page_record('/', title='Hi')
        prior = {'page_plan': {'status': 'done', 'data': {}, 'changes': [{'field': 'head.title'}]}}
        self.assertNotIn('head.title_length', topics(run(HeadHygieneCheck(), page_context(page, prior=prior))))
        self.assertIn('head.title_length', topics(run(HeadHygieneCheck(), page_context(page))))


class HreflangI18nCheckTest(unittest.TestCase):
    def test_invalid_codes_get_a_fix_and_a_missing_x_default_is_advice(self):
        entries = [{'hreflang': 'en_US', 'href': 'https://www.example.com/', 'edit': EDIT},
                   {'hreflang': 'de', 'href': 'https://www.example.com/de/'}]
        page = page_record('/', title='Home', head={'hreflang': entries, 'lang': head_field('en')})
        result = run(HreflangI18nCheck(), page_context(page))
        self.assertEqual(fields(result)['technical.hreflang']['value'], 'en-US')
        self.assertIn('hreflang.x_default', topics(result))
        self.assertEqual(result['data']['hreflang_count'], 2)

    def test_an_invalid_html_lang_without_a_suggestion_needs_the_owner(self):
        result = run(HreflangI18nCheck(), page_context(page_record('/', title='Home', head={'lang': head_field('english')})))
        change = fields(result)['technical.lang_value']
        self.assertEqual(change['status'], 'needs_input')
        self.assertIn('[VERIFY', change['value'])


class ContentQualityCheckTest(unittest.TestCase):
    def test_thin_article_with_placeholder_copy(self):
        page = page_record('/blog/launch', title='Launch', paragraphs=['Lorem ipsum dolor sit amet.'])
        result = run(ContentQualityCheck(), page_context(page))
        self.assertEqual(result['data']['page_type'], 'article')
        self.assertEqual(result['data']['threshold'], 600)
        self.assertTrue({'content.thin', 'content.placeholder'} <= topics(result))

    def test_near_duplicate_peers_come_from_the_site_pass(self):
        page = page_record('/a', title='A', paragraphs=[COPY] * 20)
        site = {'duplicates': [{'urls': ['/a', '/b'], 'method': 'simhash'}]}
        result = run(ContentQualityCheck(), page_context(page, site=site))
        self.assertEqual(result['data']['duplicate_peers'], ['/b'])
        self.assertIn('content.duplicate', topics(result))


class HeadingStructureCheckTest(unittest.TestCase):
    def test_extra_h1_is_demoted_and_skipped_levels_are_advice(self):
        page = page_record('/a', title='A', headings=[
            {'level': 1, 'text': 'Logo text', 'section': 'header', 'edit': {**EDIT, 'line': 2}},
            {'level': 1, 'text': 'Project tracking for teams', 'section': 'main', 'edit': {**EDIT, 'line': 30}},
            {'level': 2, 'text': 'Boards', 'section': 'main'},
            {'level': 4, 'text': 'Owners', 'section': 'main'}])
        result = run(HeadingStructureCheck(), page_context(page))
        extra = fields(result)['headings.h1_extra']
        self.assertEqual((extra['current'], extra['keep_h1'], extra['status']), ('Logo text', 'Project tracking for teams', 'needs_input'))
        self.assertEqual(result['data']['skipped_levels'], ['H2->H4'])
        self.assertTrue({'headings.multiple_h1', 'headings.skipped_levels'} <= topics(result))


class SecurityCheckTest(unittest.TestCase):
    def test_http_origin_needs_https(self):
        result = run(SecurityCheck(), page_context(page_record('/', title='Home'), origin='http://www.example.com'))
        self.assertEqual([c['id'] for c in result['site_changes']], ['chg_https'])
        self.assertFalse(result['data']['https'])

    def test_missing_hsts_and_a_same_host_http_image(self):
        page = page_record('/', title='Home', http={'http_status': 200, 'headers': {'content-type': 'text/html'}},
                           images=[{'src': 'http://www.example.com/hero.png', 'alt': 'Board view', 'edit': EDIT}])
        result = run(SecurityCheck(), page_context(page, site_items_owner=True))
        self.assertIn('chg_hsts', [c['id'] for c in result['site_changes']])
        self.assertEqual(fields(result)['images.src']['value'], 'https://www.example.com/hero.png')
        self.assertIn('security.headers', topics(result))


class SocialMetaCheckTest(unittest.TestCase):
    def test_no_share_tags_yet_is_one_insert_that_waits_for_a_share_image(self):
        page = page_record('/', title='Acme | Project tracking', description='Acme keeps projects on one board.',
                           head={'add_target': {**EDIT, 'kind': 'add', 'line': 4}})
        result = run(SocialMetaCheck(), page_context(page))
        (change,) = result['changes']
        self.assertEqual((change['field'], change['op'], change['status']), ('head.social', 'insert_node', 'needs_input'))
        self.assertEqual(change['value']['og:url'], 'https://www.example.com/')
        self.assertEqual(result['client_inputs'][0]['field'], 'head.og.image')

    def test_existing_tags_are_corrected_one_by_one(self):
        og = {'title': head_field('Old title'), 'image': head_field('/share.png')}
        page = page_record('/', title='Acme | Project tracking', description='Acme keeps projects on one board.',
                           head={'og': og})
        prior = {'page_plan': {'status': 'done', 'data': {'title': 'Project tracking for small teams'}}}
        result = run(SocialMetaCheck(), page_context(page, prior=prior))
        changes = fields(result)
        self.assertEqual(changes['head.og.title']['value'], 'Project tracking for small teams')
        self.assertEqual(changes['head.og.title']['op'], 'set_attr')
        self.assertEqual(changes['head.og.image']['value'], 'https://www.example.com/share.png')   # made absolute
        self.assertEqual(changes['head.og.description']['status'], 'needs_input')   # no tag yet and no head insertion point
        self.assertEqual(result['client_inputs'], [])


if __name__ == '__main__':
    unittest.main()
