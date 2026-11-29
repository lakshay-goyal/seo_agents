"""PageContext: the questions checks ask about one page (facts + earlier results), and the builder reading the
site-wide facts once per run. Contexts are built from small fragments through the real PageContextBuilder."""

import unittest

from seo_agents.exploration_report_reader.page_context_builder import PageContextBuilder, SiteContextFacts
from seo_agents.seo_optimization.seo_check_framework.page_context import HYPOTHESIS, RESEARCHED, PageContext

from page_context_fixtures import exploration_reports, intent_result, page_context, page_record

HOME = page_record('/', title='Acme | Project tracking for teams', h1='Project tracking for teams',
                   paragraphs=['Acme keeps every project on one board.'])
PRICING = page_record('/pricing', title='Pricing | Acme', h1='Pricing', paragraphs=['Plans start free.'])
POST = page_record('/blog/launch', title='We launched | Acme', h1='We launched')


class EarlierResultsTest(unittest.TestCase):
    def test_intent_plan_and_keyword_measurements_are_named_apart(self):
        prior = {'intent': intent_result(primary_query='project tracking'),
                 'page_plan': {'status': 'done', 'data': {'title': 'New title'}, 'changes': [{'field': 'head.title'}]},
                 'keyword_plan': {'status': 'done', 'data': {'placements_current': {'title': True}}},
                 'security': {'status': 'failed', 'errors': ['boom']}}
        page = page_context(HOME, other_pages=[PRICING], prior=prior)
        self.assertEqual(page.intent()['primary_query'], 'project tracking')
        self.assertEqual(page.page_plan()['title'], 'New title')
        self.assertTrue(page.page_plan_finished())
        self.assertEqual(page.keyword_placement_measurements(), {'placements_current': {'title': True}})
        self.assertEqual(page.keyword_research_plan(), {})          # the researched plan is a fact, not the check result
        self.assertEqual(page.fields_changed_by('page_plan'), {'head.title'})
        self.assertEqual(page.errors_of_failed_checks(), {'security': ['boom']})
        self.assertEqual(page.earlier_result('missing'), {})

    def test_of_wraps_a_dict_once_and_keeps_the_facts_read_only_mapping(self):
        page = page_context(HOME)
        self.assertIs(PageContext.of(page), page)
        rewrapped = PageContext.of(page, {'intent': intent_result(brand_name='Acme Inc')})
        self.assertIs(rewrapped.facts, page.facts)
        self.assertEqual(rewrapped.brand_name(), 'Acme Inc')
        self.assertEqual(page['url'], '/')
        self.assertIn('site_urls', page)
        self.assertIsNone(page.get('not-a-fact'))


class KeywordQuestionsTest(unittest.TestCase):
    KEYWORD_MAP = {'pages': {HOME['id']: {'url': '/', 'primary': 'project tracking software',
                                          'secondary': ['team task board'], 'status': 'complete'}}}

    def test_primary_keyword_rules_differ_only_in_which_source_wins(self):
        prior = {'intent': intent_result(primary_query='model guess', query_source=HYPOTHESIS)}
        page = page_context(HOME, prior=prior, keyword_map=self.KEYWORD_MAP)
        self.assertEqual(page.primary_keyword_intent_first(), 'model guess')
        self.assertEqual(page.primary_keyword_research_first(), 'project tracking software')
        self.assertEqual(page.researched_primary_and_secondary_keywords(), ['project tracking software', 'team task board'])
        without_intent = PageContext.of(page, {})
        self.assertEqual(without_intent.primary_keyword_intent_first(), 'project tracking software')
        self.assertEqual(without_intent.target_keywords()['primary'], None)

    def test_researched_plan_needs_a_primary_keyword(self):
        no_primary = {'pages': {HOME['id']: {'url': '/', 'content_gaps': ['pricing tiers']}}}
        page = page_context(HOME, keyword_map=no_primary)
        self.assertIsNone(page.researched_plan_with_primary_keyword())
        self.assertEqual(page.keyword_research_plan().get('content_gaps'), ['pricing tiers'])
        self.assertEqual(page_context(HOME, keyword_map=self.KEYWORD_MAP).researched_plan_with_primary_keyword()['primary'],
                         'project tracking software')

    def test_target_keywords_come_from_the_intent_check(self):
        prior = {'intent': intent_result(primary_query='a', secondary_queries=['b'], user_questions=['c?'],
                                         query_source=RESEARCHED, entities=['Acme Corp'], brand_name='Acme')}
        page = page_context(HOME, prior=prior)
        self.assertEqual(page.target_keywords(), {'primary': 'a', 'secondary': ['b'], 'questions': ['c?'], 'conversational': [],
                                                 'short_tail': [], 'content_gaps': [], 'source': RESEARCHED})
        self.assertEqual(page.brand_and_entity_names(), ['Acme', 'Acme Corp'])


class IdentityTest(unittest.TestCase):
    def test_brand_falls_back_to_the_first_brand_candidate(self):
        self.assertEqual(page_context(HOME, other_pages=[PRICING]).brand_name(), 'Acme')

    def test_page_type_from_intent_else_url_rules(self):
        self.assertEqual(page_context(HOME).page_type(), 'home')
        self.assertEqual(page_context(POST).page_type(), 'article')
        self.assertEqual(page_context(PRICING).page_type(), 'other')
        self.assertEqual(page_context(PRICING, prior={'intent': intent_result(page_type='product')}).page_type(), 'product')

    def test_site_type_keeps_exploration_unless_it_had_no_answer(self):
        page = page_context(PRICING, prior={'intent': intent_result(site_type='business')})
        self.assertEqual(page.site_type(), 'business')         # exploration guessed 'other' -> the intent check decides


class PageFactsTest(unittest.TestCase):
    def test_site_wide_items_owner_and_its_fallbacks(self):
        self.assertTrue(page_context(PRICING, site_items_owner=True).reports_site_wide_items())
        self.assertFalse(page_context(HOME, site_items_owner=False).reports_site_wide_items())
        self.assertTrue(page_context(HOME).reports_site_wide_items())                  # no owner mark: the home page
        self.assertFalse(page_context(PRICING, other_pages=[HOME]).reports_site_wide_items())
        self.assertTrue(page_context(POST, other_pages=[PRICING]).reports_site_wide_items())  # no '/': first model URL

    def test_headers_paths_numbers_and_head_insertion_point(self):
        page = page_record('/a', title='A page', links=[{'href': '/b', 'anchor': 'B', 'kind': 'internal', 'status': 200},
                                                        {'href': '/gone', 'anchor': 'Gone', 'kind': 'internal', 'status': 404}],
                           http={'http_status': 200, 'headers': {'Content-Type': 'text/html'}},
                           head={'add_target': {'kind': 'add', 'file': 'src/pages/a.html', 'line': 4, 'verify': 'grounded'}})
        ctx = page_context(page, other_pages=[HOME])
        self.assertEqual(ctx.response_headers(), {'content-type': 'text/html'})
        self.assertEqual(ctx.known_site_paths(), {'/', '/a', '/b'})
        self.assertEqual(ctx.numbers_allowed_without_source(), {'2026'})
        target = ctx.head_insertion_target('head.title')
        self.assertEqual((target['file'], target['placement']), ('src/pages/a.html', 'before </head>'))
        self.assertIsNone(page_context(HOME).head_insertion_target('head.title'))

    def test_outline_primary_h1_and_internal_links(self):
        page = page_record('/a', title='A', headings=[{'level': 1, 'text': 'Site name', 'section': 'header'},
                                                       {'level': 1, 'text': 'Real title', 'section': 'main'},
                                                       {'level': 2, 'text': 'Intro', 'section': 'main'},
                                                       {'level': 4, 'text': 'Deep', 'section': 'main'}],
                           links=[{'href': 'https://example.com/x', 'anchor': 'x', 'kind': 'absolute', 'rel': 'nofollow'},
                                  {'href': 'https://other.org/', 'anchor': 'o', 'kind': 'absolute', 'rel': 'nofollow'}])
        ctx = page_context(page)
        self.assertEqual(ctx.primary_h1()['text'], 'Real title')
        self.assertEqual(ctx.skipped_heading_levels_in_own_outline(), [(2, 4)])
        internal, external = ctx['links']
        self.assertTrue(ctx.has_internal_nofollow(internal))      # www / non-www are the same site
        self.assertFalse(ctx.has_internal_nofollow(external))


class BuilderReadsSiteFactsOnceTest(unittest.TestCase):
    def test_pages_of_one_run_share_the_site_wide_facts(self):
        reports = exploration_reports([HOME, PRICING, POST])
        builder = PageContextBuilder()
        first = builder.build(reports, HOME['id'], origin='https://www.example.com', run_date='2026-11-02')
        second = builder.build(reports, PRICING['id'], origin='https://www.example.com', run_date='2026-11-02')
        self.assertIs(first['site_urls'], second['site_urls'])
        self.assertIs(first['site_pages'], second['site_pages'])
        self.assertEqual(second['other_titles'], ['Acme | Project tracking for teams', 'We launched | Acme'])
        other_run = builder.build(exploration_reports([HOME, PRICING]), HOME['id'], origin='https://www.example.com')
        self.assertIsNot(other_run['site_urls'], first['site_urls'])

    def test_shared_facts_equal_the_ones_read_for_a_single_page(self):
        reports = exploration_reports([HOME, PRICING, POST])
        facts = SiteContextFacts.read(reports, origin='https://www.example.com')
        self.assertEqual(facts.other_page_titles(HOME['id']), ['Pricing | Acme', 'We launched | Acme'])
        self.assertEqual([u['url'] for u in facts.site_urls], ['/', '/pricing', '/blog/launch'])


if __name__ == '__main__':
    unittest.main()
