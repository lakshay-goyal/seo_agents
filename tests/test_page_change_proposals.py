"""PageChangeProposals: proposals of the checks in -> one consolidated set out (fact-check verdicts, scope gate, dedup,
default view, checklist), the only place a proposal's status changes; and the field table every step reads."""

import unittest

from seo_agents.seo_optimization.change_proposals import change_operations
from seo_agents.seo_optimization.change_proposals import page_change_proposals as proposals_module
from seo_agents.seo_optimization.change_proposals.change_field_meanings import meaning_of_field
from seo_agents.seo_optimization.change_proposals.page_change_proposals import (FACT_CHECK_VERDICTS, PageChangeProposals,
                                                                               fact_check_verdict, first_status,
                                                                               make_change, mark_changes_duplicating_other_pages,
                                                                               move_status, planned_duplicates)
from seo_agents.seo_optimization.seo_check_framework.page_context import PageContext

from page_context_fixtures import page_context, page_record

PAGE = page_record('/about', title='About Acme, the project tracking team', h1='About Acme',
                   paragraphs=['Acme builds project tracking software for small teams.'])
SHARED_LAYOUT = {'kind': 'literal', 'file': 'src/layouts/Base.astro', 'line': 3, 'scope': 'layout', 'shared_by': ['/', '/about'],
                 'verify': 'grounded'}
OWN_FILE = {'kind': 'literal', 'file': 'src/pages/about.astro', 'line': 12, 'verify': 'grounded'}


def target(edit, **kw):
    return change_operations.target_of(edit, **kw)


def result(*changes, **extra):
    return {'status': 'done', 'data': {}, 'changes': list(changes), **extra}


def consolidate(page, prior, checks=('page_plan', 'technical', 'social_meta', 'fact_check')):
    return PageChangeProposals.collect(PageContext.of(page, prior), checks).consolidated()


def by_field(consolidated):
    return {c['field']: c for c in consolidated.changes + consolidated.changes_more}


class FirstStatusTest(unittest.TestCase):
    def test_a_change_without_a_verified_edit_location_needs_the_owner(self):
        page = page_context(PAGE)
        self.assertEqual(make_change(page, 't', 'head.title', 'a', 'b', op='set_text', target=target(OWN_FILE))['status'], 'proposed')
        unverified = make_change(page, 't', 'head.title', 'a', 'b', op='set_text', target=target({**OWN_FILE, 'verify': 'heuristic'}))
        self.assertEqual(unverified['status'], 'needs_input')
        nowhere = make_change(page, 't', 'content.faq', None, [], op='insert_node', target=None)
        self.assertEqual(nowhere['status'], 'needs_input')
        self.assertIn('no edit location', nowhere['evidence']['target'])
        self.assertEqual(first_status('needs_input', target(OWN_FILE), 'set_text'), 'needs_input')
        platform = change_operations.platform_change('platform.https', None, 'https', where='host', hosting='vercel',
                                                     rationale='r', change_id='chg_https')
        self.assertEqual((platform['status'], platform['scope'], platform['impact']), ('proposed', 'site', 'high'))

    def test_status_only_moves_for_a_known_reason(self):
        change = make_change(page_context(PAGE), 't', 'head.title', 'a', 'b', op='set_text', target=target(OWN_FILE))
        move_status(change, proposals_module.DUPLICATES_ANOTHER_PAGE)
        self.assertEqual(change['status'], 'needs_input')
        with self.assertRaises(KeyError):
            move_status(change, 'because')


class FactCheckVerdictsTest(unittest.TestCase):
    def test_verdicts_are_applied_to_copies_and_a_fact_check_block_survives_the_gate(self):
        page = page_context(PAGE)
        claim = make_change(page, 'page_plan', 'content.section[0]', None, {'heading': 'Awards', 'blocks': []},
                            op='insert_node', target=target(SHARED_LAYOUT))       # page-specific copy on a shared layout
        placeholder = make_change(page, 'page_plan', 'content.direct_answer', None, 'Founded [VERIFY: year]',
                                  op='insert_node', target=target(OWN_FILE))
        verdicts = [fact_check_verdict('page_plan', 0, claim, {'unsupported_claims': [{'sentence': 'x'}]}, 'unsupported'),
                    fact_check_verdict('page_plan', 1, placeholder, {'placeholders': ['[VERIFY: year]']}, 'placeholder')]
        prior = {'page_plan': result(claim, placeholder), 'fact_check': result(**{FACT_CHECK_VERDICTS: verdicts})}
        out = by_field(consolidate(page, prior))
        blocked = out['content.section[0]']
        self.assertEqual((blocked['status'], blocked['blocked_by']), ('blocked', 'fact_check'))
        self.assertIn('scope', blocked['evidence'])                     # the gate ran (and asked for needs_input) first
        self.assertEqual(blocked['evidence']['fact_check'], {'unsupported_claims': [{'sentence': 'x'}]})
        self.assertEqual(out['content.direct_answer']['status'], 'needs_input')
        self.assertEqual(claim['status'], 'proposed')                   # the page plan's own result is untouched
        self.assertNotIn('fact_check', claim['evidence'])

    def test_supported_claims_keep_their_status(self):
        page = page_context(PAGE)
        change = make_change(page, 'page_plan', 'head.description', 'old', 'Acme builds project tracking software.',
                             op='set_text', target=target(OWN_FILE))
        prior = {'page_plan': result(change),
                 'fact_check': result(**{FACT_CHECK_VERDICTS: [fact_check_verdict('page_plan', 0, change, {}, 'supported')]})}
        self.assertEqual(by_field(consolidate(page, prior))['head.description']['status'], 'proposed')


class ScopeGateTest(unittest.TestCase):
    def test_shared_shell_head_changes_wait_for_prerendering(self):
        shell = page_record('/about', title='Acme', head_scope='shared-shell')
        page = page_context(shell)
        title = make_change(page, 'page_plan', 'head.title', 'Acme', 'About Acme, the project tracking team', op='set_text',
                            target=target({'kind': 'literal', 'file': 'index.html', 'line': 7, 'verify': 'grounded'}))
        out = consolidate(page, {'page_plan': result(title)})
        change = by_field(out)['head.title']
        self.assertEqual((change['status'], change['depends_on']), ('blocked', ['chg_prerender']))
        self.assertEqual(change['shell_location']['file'], 'index.html')
        self.assertEqual(change['target']['key'], 'route:/about:head.title')
        self.assertTrue(out.needs_prerender)
        self.assertEqual(out.checklist['title_tag'], {'before': False, 'after': 'blocked'})

    def test_shared_layout_head_changes_get_one_per_route_head_platform_change(self):
        page = page_context(page_record('/about', title='Acme', head_scope='layout'))
        title = make_change(page, 'page_plan', 'head.title', 'Acme', 'About Acme, the team', op='set_text', target=target(SHARED_LAYOUT))
        description = make_change(page, 'page_plan', 'head.description', None, 'Acme builds project tracking software.',
                                  op='set_attr', target=target(SHARED_LAYOUT, attr='content'))
        out = consolidate(page, {'page_plan': result(title, description)})
        self.assertEqual({c['depends_on'][0] for c in out.changes}, {'chg_per_route_head'})
        self.assertEqual([c['id'] for c in out.site_changes], ['chg_per_route_head'])
        self.assertFalse(out.needs_prerender)


class ConsolidationTest(unittest.TestCase):
    def test_identical_proposals_collapse_and_conflicting_ones_name_each_other(self):
        page = page_context(PAGE)
        canonical = make_change(page, 'technical', 'technical.canonical', None, 'https://www.example.com/about',
                                op='set_attr', target=target(OWN_FILE, attr='href'))
        twin = dict(canonical, check='page_plan', evidence={'facts': []}, depends_on=[], conflicts_with=[], supersedes=[])
        rival = make_change(page, 'social_meta', 'technical.canonical', None, 'https://example.com/about', op='set_text',
                            target=target(OWN_FILE, attr='href'))
        out = consolidate(page, {'page_plan': result(twin), 'technical': result(canonical), 'social_meta': result(rival)})
        kept = out.changes + out.changes_more
        self.assertEqual(len(kept), 2)
        first, second = kept
        self.assertEqual(first['conflicts_with'], [second['id']])
        self.assertEqual(second['conflicts_with'], [first['id']])

    def test_default_view_holds_fifteen_confident_changes(self):
        page = page_context(PAGE)
        changes = [make_change(page, 'technical', f'images.alt[{i}]', None, f'alt {i}', op='set_attr',
                               target=target({**OWN_FILE, 'line': 100 + i}), confidence=0.9) for i in range(17)]
        changes.append(make_change(page, 'technical', 'images.dimensions', None, '1x1', op='set_attr',
                                   target=target({**OWN_FILE, 'line': 300}), confidence=0.4))
        out = consolidate(page, {'technical': result(*changes)})
        self.assertEqual(len(out.changes), 15)
        self.assertEqual(len(out.changes_more), 3)
        self.assertIn('images.dimensions', {c['field'] for c in out.changes_more})

    def test_client_inputs_are_asked_once_and_serves_names_the_keyword(self):
        page = page_context(PAGE)
        ask = change_operations.client_input(page, 'Production origin', field='technical.canonical')
        description = make_change(page, 'page_plan', 'head.description', None,
                                  'Acme builds project tracking software for small teams.', op='set_attr',
                                  target=target(OWN_FILE, attr='content'))
        prior = {'intent': {'status': 'done', 'data': {'primary_query': 'project tracking software'}},
                 'page_plan': result(description, client_inputs=[ask]), 'technical': result(client_inputs=[dict(ask)])}
        out = consolidate(page, prior)
        self.assertEqual(out.client_inputs, [ask])
        self.assertEqual(by_field(out)['head.description']['serves'], ['project tracking software'])
        self.assertEqual(out.keyword_coverage['primary_placements']['meta_description'], {'before': False, 'after': True})


class SiteDuplicatesTest(unittest.TestCase):
    def test_a_title_planned_on_two_pages_needs_the_owner_on_both(self):
        pages = {}
        for url in ('/a', '/b'):
            page = page_context(page_record(url, title='Old'))
            change = make_change(page, 'page_plan', 'head.title', 'Old', 'Acme Projects', op='set_text', target=target(OWN_FILE))
            prior = {'page_plan': {'status': 'done', 'data': {'title': 'Acme Projects'}},
                     'qa': {'status': 'done', 'data': {'changes': [change], 'changes_more': []}}}
            pages[page['page_id']] = PageContext.of(page, prior)
        duplicates = planned_duplicates(pages)
        self.assertEqual(duplicates['title'], [{'value': 'acme projects', 'pages': list(pages)}])
        updated = mark_changes_duplicating_other_pages(pages, duplicates)
        a, b = list(pages)
        marked = updated[a]['qa']['data']['changes'][0]
        self.assertEqual((marked['status'], marked['conflicts_with']), ('needs_input', [f'page:{b}']))
        self.assertEqual(pages[a].earlier_result('qa')['data']['changes'][0]['status'], 'proposed')   # earlier result kept
        self.assertEqual(mark_changes_duplicating_other_pages(pages, planned_duplicates({a: pages[a]})), {})


class ChangeFieldMeaningsTest(unittest.TestCase):
    def test_rows_families_and_indexed_fields(self):
        self.assertTrue(meaning_of_field('head.og.image').in_document_head)
        self.assertEqual(meaning_of_field('head.og.image').head_recipe_key, 'og')
        self.assertEqual(meaning_of_field('head.twitter.card').checklist_items, ())
        self.assertEqual(meaning_of_field('headings.h1').impact, 'high')
        self.assertEqual(meaning_of_field('headings.h1_extra').impact, 'medium')
        self.assertTrue(meaning_of_field('headings.h1_extra').page_specific)
        self.assertFalse(meaning_of_field('headings.h2').page_specific)
        self.assertTrue(meaning_of_field('content.section[3]').per_rendered_instance)
        self.assertFalse(meaning_of_field('images.alt_template').per_rendered_instance)
        self.assertEqual(meaning_of_field('links.href').impact, 'low')
        self.assertEqual(meaning_of_field('content.direct_answer').keyword_placement, 'first_100_words')
        self.assertEqual(meaning_of_field('indexability.googlebot_meta').impact, 'low')
        self.assertTrue(meaning_of_field('technical.lang_value').in_document_head)


if __name__ == '__main__':
    unittest.main()
