"""Off-page SEO stage (step 6): discovery, evaluation, outreach safety, ledger, monitoring, measurement.

Everything runs offline: the web is a dict of fake pages, search and backlink providers are fakes, and the model is a
fake chat model. Scenario numbers refer to the task's required test list.
"""

import json
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import httpx

from seo_agents.external_service_clients.keyword_data_apis.cached_http_transport import HttpTransport, ProviderError
from seo_agents.external_service_clients.keyword_data_apis.dataforseo_client import DataForSEOClient
from seo_agents.external_service_clients.off_page_data_apis.dataforseo_backlinks_client import DataForSeoBacklinksClient
from seo_agents.external_service_clients.off_page_data_apis.google_analytics_data_client import GoogleAnalyticsDataClient
from seo_agents.external_service_clients.off_page_data_apis.hunter_domain_search_client import HunterDomainSearchClient
from seo_agents.external_service_clients.off_page_data_apis.public_web_page_client import PublicWebPageClient
from seo_agents.off_page_seo.backlink_monitoring.backlink_verifier import BacklinkVerifier
from seo_agents.off_page_seo.backlink_monitoring.placement_monitor import PlacementMonitor
from seo_agents.off_page_seo.off_page_domain_models import (ActionCategory, CompetitorKind, Competitor, Evidence,
                                                            EvidenceKind, Opportunity, OpportunityType, OutreachDraft,
                                                            OutreachStatus, RiskLevel, TargetPage, TargetSiteProfile)
from seo_agents.off_page_seo.off_page_seo_settings import OffPageSettings, score_weights_from_env
from seo_agents.off_page_seo.off_page_seo_workflow import OffPageSeoWorkflow
from seo_agents.off_page_seo.opportunity_discovery.broken_link_building_strategy import BrokenLinkBuildingStrategy
from seo_agents.off_page_seo.opportunity_discovery.competitor_backlink_gap_strategy import CompetitorBacklinkGapStrategy
from seo_agents.off_page_seo.opportunity_discovery.discovery_context import DiscoveryContext
from seo_agents.off_page_seo.opportunity_discovery.opportunity_discovery_strategy_factory import OpportunityDiscoveryStrategyFactory
from seo_agents.off_page_seo.opportunity_discovery.unlinked_brand_mention_strategy import UnlinkedBrandMentionStrategy
from seo_agents.off_page_seo.opportunity_evaluation.opportunity_deduplicator import OpportunityDeduplicator
from seo_agents.off_page_seo.opportunity_evaluation.opportunity_matcher import OpportunityMatcher
from seo_agents.off_page_seo.opportunity_evaluation.opportunity_prioritizer import OpportunityPrioritizer
from seo_agents.off_page_seo.opportunity_evaluation.publisher_credibility_evaluator import PublisherCredibilityEvaluator
from seo_agents.off_page_seo.outreach_ledger.outreach_execution_gate import OutreachBlocked, OutreachExecutionGate
from seo_agents.off_page_seo.outreach_ledger.outreach_ledger import LedgerTransitionError, OutreachLedger
from seo_agents.off_page_seo.outreach_ledger.outreach_senders import OutboxFileOutreachSender, SmtpOutreachSender
from seo_agents.off_page_seo.outreach_ledger.outreach_status_transitions import HUMAN, SYSTEM
from seo_agents.off_page_seo.outreach_preparation.contact_route_finder import ContactRouteFinder
from seo_agents.off_page_seo.outreach_preparation.llm_outreach_draft_writer import LlmOutreachDraftWriter, OffPageSkillWriter
from seo_agents.off_page_seo.outreach_preparation.outreach_draft_preparer import OutreachDraftPreparer
from seo_agents.off_page_seo.outreach_preparation.outreach_draft_validator import OutreachDraftRejected, OutreachDraftValidator
from seo_agents.off_page_seo.outreach_preparation.outreach_packet_builder import OPT_OUT_SENTENCE, OutreachPacketBuilder
from seo_agents.off_page_seo.outreach_preparation.template_outreach_draft_writer import TemplateOutreachDraftWriter
from seo_agents.off_page_seo.performance_measurement.off_page_performance_reporter import OffPagePerformanceReporter
from seo_agents.off_page_seo.publisher_inspection.html_document_parser import parse_html_document
from seo_agents.off_page_seo.publisher_inspection.publisher_page_signals import publisher_page_signals
from seo_agents.report_publishing.commit_budget_planner import commit_priority
from seo_agents.report_publishing.pull_request_body_renderer import summary_markdown
from seo_agents.shared.errors.exceptions import ConfigurationError
from seo_agents.shared.workflow_support.json_file_cache import JsonFileCache

FIXTURE = Path(__file__).parent / 'fixtures' / 'onpage' / 'vite-spa' / 'seo_reports'
TOPIC_TEXT = ' '.join(['Web performance and software engineering guides for building fast, reliable web products.'] * 25)
SENDER_ENV = {'SEO_OFFPAGE_SENDER_NAME': 'Ada Tester', 'SEO_OFFPAGE_SENDER_EMAIL': 'ada@example.com',
              'SEO_OFFPAGE_SENDER_POSTAL_ADDRESS': '1 Test Street, Testville'}


# ---------------------------------------------------------------- fakes
class Clock:
    def __init__(self, now='2026-11-07T10:00:00Z'):
        self.value = now

    def __call__(self):
        return self.value


class FakeWeb:
    """url -> (status, html[, headers]) or an Exception. robots.txt is always missing (allow-all)."""

    def __init__(self, pages=None):
        self.pages = dict(pages or {})
        self.requests = []

    def __call__(self, method, url):
        self.requests.append((method, url))
        if url.endswith('/robots.txt'):
            return 404, url, {}, ''
        value = self.pages.get(url, (404, ''))
        if isinstance(value, Exception):
            raise value
        status, html, *rest = value
        headers = {'content-type': 'text/html; charset=utf-8', **(rest[0] if rest else {})}
        return status, url, headers, html


def page_client(web):
    return PublicWebPageClient(get=web, cache=JsonFileCache(tempfile.mkdtemp(), enabled=False), host_delay=0, enabled=True)


class FakeSearch:
    def __init__(self, routes=None):
        self.routes = routes or {}
        self.queries = []

    def search(self, query, limit=10):
        self.queries.append(query)
        for needle, results in self.routes.items():
            if needle in query:
                return [{'position': i + 1, 'url': url, 'domain': url.split('/')[2], 'title': 't'}
                        for i, url in enumerate(results)][:limit]
        return []


class NoBacklinks:
    available = False


class FakeBacklinks:
    available = True

    def __init__(self, intersections, page_rows=None, broken_rows=None):
        self.intersections, self.page_rows, self.broken_rows = intersections, page_rows or {}, broken_rows or {}
        self.calls = []

    def domain_intersection(self, competitors, exclude, limit=100):
        self.calls.append(('intersection', tuple(competitors), exclude))
        return self.intersections.get(competitors[0], [])

    def backlinks(self, target, limit=100, only_broken_targets=False, referring_domain=None):
        self.calls.append(('backlinks', target, only_broken_targets, referring_domain))
        if only_broken_targets:
            return self.broken_rows.get(target, [])
        return self.page_rows.get((target, referring_domain), [])

    def backlink_competitors(self, domain, limit=10):
        return []


def article(title, body, *, extra='', lang='en'):
    return (f'<html lang="{lang}"><head><title>{title}</title></head><body><h1>{title}</h1><p>By Jane Doe</p>'
            f'<time datetime="2026-01-02">Jan 2, 2026</time><p>{body}</p>{extra}'
            '<a href="/about">About us</a><a href="/contact">Contact</a><a href="/privacy">Privacy policy</a></body></html>')


def target_profile(**overrides):
    pages = [TargetPage('p_home', 'https://client.example/', 'Client Studio', ['Web performance consulting'],
                        primary_keyword='web performance consulting'),
             TargetPage('p_guide', 'https://client.example/web-performance-guide', 'Web performance guide',
                        ['Core Web Vitals explained', 'Image optimization', 'Caching strategies'],
                        primary_keyword='web performance guide', is_linkable_asset=True,
                        asset_reasons=['title/headings describe a reference resource'])]
    values = {'origin': 'https://client.example', 'domain': 'client.example', 'brand': 'Client Studio',
                  'brand_variants': ['Client Studio'], 'site_type': 'business', 'offering': 'web performance consulting',
                  'audience': ['developers'], 'seed_topics': ['web performance', 'core web vitals'], 'market_country': 'US',
                  'market_language': 'en', 'pages': pages}
    values.update(overrides)
    return TargetSiteProfile(**values)


def context_for(web=None, search=None, backlinks=None, settings=None):
    return DiscoveryContext(page_client=page_client(web or FakeWeb()), web_search=search or FakeSearch(),
                            backlinks=backlinks or NoBacklinks(), settings=settings or OffPageSettings(), now=Clock())


def evaluate_and_decide(opportunity, profile, settings=None):
    settings = settings or OffPageSettings()
    opportunity.evaluation = PublisherCredibilityEvaluator(score_weights_from_env('')).evaluate(opportunity, profile)
    opportunity.match = OpportunityMatcher().match(opportunity, profile)
    OpportunityPrioritizer().prioritize(opportunity, settings)
    return opportunity


def inspected(url, html, profile, **fields):
    document = parse_html_document(html, url)
    opportunity = Opportunity(type=fields.pop('type', OpportunityType.RESOURCE_PAGE), prospect_domain=url.split('/')[2],
                              prospect_url=url, title=document.title, rationale='test', sources=['test'], **fields)
    opportunity.page_text = document.text[:4000]
    opportunity.page_signals = publisher_page_signals(document, url, profile.domain)
    opportunity.evidence.append(Evidence('page_fetch', EvidenceKind.OBSERVED, 'page fetched', url=url))
    return opportunity


def ready_entry(ledger, *, domain='pub.example', route='editor@pub.example', sender_name='Ada Tester'):
    """A ledger entry with an approved-able email draft, as the pipeline would leave it."""
    opportunity = Opportunity(type=OpportunityType.RESOURCE_PAGE, prospect_domain=domain,
                              prospect_url=f'https://{domain}/resources', title='Resources', rationale='fits',
                              sources=['test'])
    opportunity.action = ActionCategory.READY_FOR_OUTREACH
    opportunity.outreach = OutreachDraft(opportunity_id=opportunity.id, channel='email', contact_route=route,
                                         subject='A possible addition', body='Hi,\n\nA short note.\n\nBest,\n' + sender_name
                                         + '\n\n' + OPT_OUT_SENTENCE, suggested_resource_url='https://client.example/x',
                                         suggested_anchor=None, writer='template', packet_hash='h1')
    ledger.upsert_opportunity(opportunity)
    return opportunity.id


# ---------------------------------------------------------------- parsing
class HtmlParsingTests(unittest.TestCase):
    def test_links_rel_hidden_context_and_head_facts(self):
        html = ('<html lang="en-GB"><head><title>T</title><meta name="robots" content="noindex, follow">'
                '<link rel="canonical" href="/canonical"></head><body><p>Intro text before the link</p>'
                '<p>Read <a href="https://client.example/guide" rel="sponsored nofollow">the guide</a> today.</p>'
                '<div style="display:none"><a href="https://spam.example">cheap loans</a></div>'
                '<a href="mailto:editor@pub.example?subject=x">mail</a><script>var x = "not text";</script></body></html>')
        document = parse_html_document(html, 'https://pub.example/page')
        self.assertEqual(document.lang, 'en-gb')
        self.assertEqual(document.meta_robots, {'noindex', 'follow'})
        self.assertEqual(document.canonical, 'https://pub.example/canonical')
        self.assertEqual(document.emails, ['editor@pub.example'])
        link = next(l for l in document.links if 'client.example' in l.href)
        self.assertEqual(link.rel, ['sponsored', 'nofollow'])
        self.assertIn('Read the guide today', link.context)
        self.assertTrue(next(l for l in document.links if 'spam.example' in l.href).hidden)
        self.assertNotIn('not text', document.text)
        self.assertNotIn('cheap loans', document.text)

    def test_malformed_html_does_not_raise(self):
        document = parse_html_document('<html><body><a href="https://x.example">unclosed <p><<</body', 'https://p.example/')
        self.assertEqual(document.links[0].href, 'https://x.example')


# ---------------------------------------------------------------- evaluation
class EvaluationTests(unittest.TestCase):
    def setUp(self):
        self.profile = target_profile()

    def test_1_valid_relevant_opportunity_is_ready_for_outreach(self):
        links = ''.join(f'<li><a href="https://tool{i}.example/">web performance tool {i}</a></li>' for i in range(6))
        opportunity = inspected('https://pub.example/resources',
                                article('Web performance resources', TOPIC_TEXT, extra=f'<ul>{links}</ul>'), self.profile)
        evaluate_and_decide(opportunity, self.profile)
        self.assertEqual(opportunity.evaluation.risk.level, RiskLevel.LOW)
        self.assertEqual(opportunity.action, ActionCategory.READY_FOR_OUTREACH, opportunity.action_reasons)
        self.assertEqual(opportunity.match.page_id, 'p_guide')
        self.assertGreater(opportunity.evaluation.score, 55)
        self.assertTrue(opportunity.evaluation.reasons)

    def test_2_high_authority_but_irrelevant_site_is_not_ready(self):
        body = ' '.join(['Slow cooked recipes, baking bread and seasonal dinner ideas for families.'] * 25)
        opportunity = inspected('https://bigfood.example/recipes', article('Best dinner recipes', body), self.profile)
        opportunity.provider_metrics = {'domain_rank': 950, 'source': 'dataforseo_backlinks'}
        evaluate_and_decide(opportunity, self.profile)
        codes = {f.code for f in opportunity.evaluation.risk.findings}
        self.assertIn('high_authority_irrelevant', codes)
        self.assertNotEqual(opportunity.action, ActionCategory.READY_FOR_OUTREACH)

    def test_3_link_farm_is_rejected_even_with_a_high_score(self):
        links = ''.join(f'<a href="https://s{i}.example/">cheap casino loans {i}</a>' for i in range(70))
        html = article('Web performance resources', 'Web performance. Buy a guest post here, permanent dofollow links for '
                       'sale. ' + TOPIC_TEXT[:300], extra=links)
        opportunity = inspected('https://farm.example/links', html, self.profile)
        opportunity.provider_metrics = {'domain_rank': 900, 'backlinks_spam_score': 5, 'source': 'dataforseo_backlinks'}
        evaluate_and_decide(opportunity, self.profile)
        self.assertEqual(opportunity.evaluation.risk.level, RiskLevel.CRITICAL)
        self.assertEqual(opportunity.action, ActionCategory.REJECTED)
        codes = {f.code for f in opportunity.evaluation.risk.findings}
        self.assertTrue({'link_selling', 'link_farm_footprint'} <= codes, codes)
        self.assertEqual(opportunity.priority, 0.0)

    def test_4_missing_metrics_lower_confidence_instead_of_scoring_zero(self):
        opportunity = inspected('https://pub.example/resources', article('Web performance resources', TOPIC_TEXT), self.profile)
        evaluate_and_decide(opportunity, self.profile)
        evaluation = opportunity.evaluation
        self.assertIn('organic_visibility', evaluation.missing_data)
        self.assertIn('link_profile_quality', evaluation.missing_data)
        self.assertLess(evaluation.confidence, 1.0)
        unknown = next(f for f in evaluation.factors if f.name == 'organic_visibility')
        self.assertIsNone(unknown.value)
        self.assertGreater(evaluation.score, 50)   # renormalised over known factors, not dragged down by unknowns

    def test_4_conflicting_authority_metrics_go_to_manual_review(self):
        opportunity = inspected('https://pub.example/resources', article('Web performance resources', TOPIC_TEXT), self.profile)
        opportunity.provider_metrics = {'domain_rank': 60, 'source': 'a',
                                        'authority_estimates': [{'source': 'a', 'domain_rank': 60},
                                                                {'source': 'b', 'domain_rank': 590}]}
        evaluate_and_decide(opportunity, self.profile)
        self.assertTrue(opportunity.evaluation.conflicts)
        self.assertEqual(opportunity.action, ActionCategory.MANUAL_REVIEW)

    def test_9_uninspectable_publisher_requires_verification(self):
        opportunity = Opportunity(type=OpportunityType.COMPETITOR_BACKLINK_GAP, prospect_domain='quiet.example',
                                  prospect_url=None, title=None, rationale='gap', details={'inspection_error': 'HTTP 403'})
        evaluate_and_decide(opportunity, self.profile)
        self.assertEqual(opportunity.action, ActionCategory.REQUIRES_ADDITIONAL_VERIFICATION)

    def test_custom_weights_are_normalised_and_invalid_ones_ignored(self):
        weights = score_weights_from_env('{"topical_relevance": 3, "editorial_quality": 1, "organic_visibility": 0,'
                                         ' "audience_geo_relevance": 0, "link_profile_quality": 0, "trust_transparency": 0}')
        self.assertAlmostEqual(weights['topical_relevance'], 0.75)
        self.assertEqual(score_weights_from_env('not json')['topical_relevance'], 0.30)


class DeduplicationTests(unittest.TestCase):
    def test_5_duplicates_from_different_sources_are_merged_with_all_evidence(self):
        first = Opportunity(type=OpportunityType.RESOURCE_PAGE, prospect_domain='www.pub.example',
                            prospect_url='https://www.pub.example/resources/?utm_source=x', title='R', rationale='a',
                            sources=['web_search'], evidence=[Evidence('web_search', EvidenceKind.OBSERVED, 'found by search')])
        second = Opportunity(type=OpportunityType.RESOURCE_PAGE, prospect_domain='pub.example',
                             prospect_url='https://pub.example/resources', title=None, rationale='b',
                             sources=['dataforseo'], evidence=[Evidence('dataforseo', EvidenceKind.THIRD_PARTY_ESTIMATE, 'listed')])
        second.provider_metrics = {'domain_rank': 300}
        domain_level = Opportunity(type=OpportunityType.RESOURCE_PAGE, prospect_domain='pub.example', prospect_url=None,
                                   title=None, rationale='c', sources=['partner_list'])
        mention = Opportunity(type=OpportunityType.UNLINKED_BRAND_MENTION, prospect_domain='pub.example',
                              prospect_url='https://pub.example/resources', title=None, rationale='d', sources=['mentions'])
        merged, stats = OpportunityDeduplicator().deduplicate([first, second, domain_level, mention])
        self.assertEqual(stats, {'input': 4, 'output': 2, 'merged': 2})
        resource = next(o for o in merged if o.type == OpportunityType.RESOURCE_PAGE)
        self.assertEqual(resource.sources, ['web_search', 'dataforseo', 'partner_list'])
        self.assertEqual(len(resource.evidence), 2)
        self.assertEqual(resource.provider_metrics['domain_rank'], 300)
        self.assertEqual(resource.details['also_found_as'], ['unlinked_brand_mention'])


# ---------------------------------------------------------------- discovery strategies
class DiscoveryTests(unittest.TestCase):
    def setUp(self):
        self.profile = target_profile()

    def broken_link_setup(self, anchor):
        page = article('Web performance reading list', TOPIC_TEXT,
                       extra=f'<p>Also worth reading: <a href="https://dead.example/old">{anchor}</a> which explains it.</p>')
        web = FakeWeb({'https://pub.example/list': (200, page), 'https://dead.example/old': (404, '')})
        context = context_for(web)
        context.extras['resource_pages'] = ['https://pub.example/list']
        found = BrokenLinkBuildingStrategy().discover(self.profile, [], context)
        return found, context

    def test_6_broken_link_with_a_genuine_replacement(self):
        found, context = self.broken_link_setup('web performance guide to caching strategies')
        self.assertEqual(len(found), 1)
        opportunity = evaluate_and_decide(found[0], self.profile)
        self.assertEqual(opportunity.details['broken_status'], 404)
        self.assertEqual(opportunity.match.page_id, 'p_guide')
        self.assertEqual(opportunity.action, ActionCategory.READY_FOR_OUTREACH, opportunity.action_reasons)
        self.assertIn('broken_link_building:provider', context.unavailable)   # provider path honestly marked unused

    def test_7_broken_link_without_a_suitable_replacement(self):
        found, _ = self.broken_link_setup('sourdough starter feeding schedule')
        opportunity = evaluate_and_decide(found[0], self.profile)
        self.assertEqual(opportunity.action, ActionCategory.REQUIRES_NEW_CONTENT_RESEARCH, opportunity.action_reasons)

    def test_broken_link_that_was_fixed_or_is_only_blocked_is_not_reported(self):
        page = article('Web performance reading list', TOPIC_TEXT, extra='<a href="https://blocked.example/x">guide</a>')
        web = FakeWeb({'https://pub.example/list': (200, page), 'https://blocked.example/x': (403, '')})
        context = context_for(web)
        context.extras['resource_pages'] = ['https://pub.example/list']
        self.assertEqual(BrokenLinkBuildingStrategy().discover(self.profile, [], context), [])

    def test_8_unlinked_brand_mention_and_already_linked_page(self):
        mention = article('Agencies we like', 'We worked with Client Studio on web performance. ' + TOPIC_TEXT)
        linked = article('Partners', 'Client Studio <a href="https://client.example/">site</a> web performance.')
        web = FakeWeb({'https://blog.example/agencies': (200, mention), 'https://other.example/partners': (200, linked)})
        search = FakeSearch({'"Client Studio"': ['https://blog.example/agencies', 'https://other.example/partners',
                                                  'https://www.linkedin.com/company/client-studio']})
        context = context_for(web, search)
        found = UnlinkedBrandMentionStrategy().discover(self.profile, [], context)
        self.assertEqual([o.prospect_url for o in found], ['https://blog.example/agencies'])
        self.assertIn('Client Studio', found[0].details['mention_text'])
        self.assertFalse(found[0].details['ambiguous_brand'])
        self.assertEqual([e['page_url'] for e in context.existing_links_observed], ['https://other.example/partners'])
        self.assertEqual(search.queries, ['"Client Studio" -site:client.example'])
        self.assertEqual([m['url'] for m in context.extras['profile_mentions']], ['https://www.linkedin.com/company/client-studio'])

    def test_9_ambiguous_brand_mention_requires_verification(self):
        profile = target_profile(brand='Nova', brand_variants=['Nova'])
        web = FakeWeb({'https://astro.example/stars': (200, article('Supernova facts', 'A nova is a star that brightens. '
                                                                     'Nova explosions are common in binaries. ' * 20))})
        context = context_for(web, FakeSearch({'"Nova"': ['https://astro.example/stars']}))
        found = UnlinkedBrandMentionStrategy().discover(profile, [], context)
        self.assertTrue(found[0].details['ambiguous_brand'])
        evaluate_and_decide(found[0], profile)
        self.assertNotEqual(found[0].action, ActionCategory.READY_FOR_OUTREACH)

    def test_competitor_gap_prefers_sites_linking_to_several_competitors(self):
        rows = lambda *domains: [{'referring_domain': d, 'per_target': {}, 'intersections': 1} for d in domains]
        backlinks = FakeBacklinks(
            {'rival-a.example': rows('both.example', 'only-a.example'), 'rival-b.example': rows('both.example')},
            page_rows={('rival-a.example', 'both.example'): [{'url_from': 'https://both.example/perf', 'url_to': 'https://rival-a.example/g',
                                                               'anchor': 'performance guide', 'dofollow': True,
                                                               'page_from_title': 'Performance links'}]})
        competitors = [Competitor('rival-a.example', [CompetitorKind.SEARCH]), Competitor('rival-b.example', [CompetitorKind.BUSINESS])]
        found = CompetitorBacklinkGapStrategy().discover(self.profile, competitors, context_for(backlinks=backlinks))
        self.assertEqual(found[0].prospect_domain, 'both.example')
        self.assertEqual(found[0].prospect_url, 'https://both.example/perf')
        self.assertEqual(found[0].details['links_to_competitors'], ['rival-a.example', 'rival-b.example'])
        self.assertTrue(all(e.kind == EvidenceKind.THIRD_PARTY_ESTIMATE for e in found[0].evidence))
        self.assertIn(('intersection', ('rival-a.example',), 'client.example'), backlinks.calls)

    def test_10_missing_credentials_are_reported_never_guessed(self):
        transport = HttpTransport(httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(500))), sleep=lambda s: None)
        backlinks = DataForSeoBacklinksClient(DataForSEOClient(None, None, transport))
        self.assertFalse(backlinks.available)
        context = context_for(backlinks=backlinks)
        competitors = [Competitor('rival.example', [CompetitorKind.SEARCH])]
        self.assertEqual(CompetitorBacklinkGapStrategy().discover(self.profile, competitors, context), [])
        self.assertIn('competitor_backlink_gap', context.unavailable)
        with self.assertRaisesRegex(ProviderError, 'hunter: credentials not configured'):
            HunterDomainSearchClient(transport).domain_contacts('pub.example')
        measurement = OffPagePerformanceReporter().report(OutreachLedger(Path(tempfile.mkdtemp()) / 'l.json'), [],
                                                          gsc=None, ga4=GoogleAnalyticsDataClient(transport))
        self.assertFalse(measurement['referral_traffic']['available'])
        self.assertFalse(measurement['organic_search']['available'])

    def test_11_rate_limited_provider_is_retried_then_recorded_as_unavailable(self):
        hits = []

        def handler(request):
            hits.append(request.url.path)
            return httpx.Response(429, headers={'retry-after': '0'}, json={})
        transport = HttpTransport(httpx.Client(transport=httpx.MockTransport(handler)), max_retries=2, sleep=lambda s: None)
        backlinks = DataForSeoBacklinksClient(DataForSEOClient('login', 'password', transport))
        context = context_for(backlinks=backlinks)
        found = CompetitorBacklinkGapStrategy().discover(self.profile, [Competitor('rival.example', [CompetitorKind.SEARCH])], context)
        self.assertEqual(found, [])
        self.assertEqual(len(hits), 3)   # first try + 2 retries
        self.assertIn('HTTP 429', context.unavailable['competitor_backlink_gap'])
        self.assertNotIn('password', json.dumps(context.unavailable))

    def test_11_unavailable_page_and_search_failures_do_not_stop_discovery(self):
        class BrokenSearch:
            def search(self, query, limit=10):
                raise TimeoutError('search timed out')
        web = FakeWeb({'https://pub.example/a': httpx.ConnectTimeout('slow')})
        context = context_for(web, BrokenSearch())
        self.assertEqual(context.search('anything'), [])
        page, document = context.fetch_document('https://pub.example/a')
        self.assertIsNone(document)
        self.assertIn('ConnectTimeout', page.error)
        self.assertTrue(context.errors)

    def test_12_malformed_provider_responses_are_tolerated(self):
        body = {'status_code': 20000, 'cost': 0, 'tasks': [{'status_code': 20000, 'result': [{'items': [
            None, {'domain_intersection': 'oops'}, {'domain_intersection': {'1': {'target': 'www.good.example', 'rank': 120}},
                                                     'summary': {'intersections_count': 1}},
            {'domain_intersection': {'7': {'target': 'out-of-range.example'}}}]}]}]}
        transport = HttpTransport(httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(200, json=body))),
                                  sleep=lambda s: None)
        rows = DataForSeoBacklinksClient(DataForSEOClient('l', 'p', transport)).domain_intersection(['rival.example'], 'client.example')
        self.assertEqual([r['referring_domain'] for r in rows], ['good.example'])
        ga4_body = {'rows': [{'dimensionValues': [{'value': 'pub.example'}]},
                             {'dimensionValues': [{'value': 'pub.example'}, {'value': '/'}],
                              'metricValues': [{'value': '12'}, {'value': 'x'}, {'value': '1'}]}]}

        def ga4_handler(request):
            if 'oauth2' in str(request.url):
                return httpx.Response(200, json={'access_token': 't'})
            return httpx.Response(200, json=ga4_body)
        ga4 = GoogleAnalyticsDataClient(HttpTransport(httpx.Client(transport=httpx.MockTransport(ga4_handler)), sleep=lambda s: None),
                                        property_id='1', client_id='c', client_secret='s', refresh_token='r')
        self.assertEqual(ga4.referral_sessions('2026-10-01', '2026-10-28'),
                         [{'source': 'pub.example', 'landing_page': '/', 'sessions': 12, 'engaged_sessions': None, 'key_events': 1}])

    def test_strategy_factory_order_and_filter(self):
        factory = OpportunityDiscoveryStrategyFactory()
        names = factory.names()
        self.assertLess(names.index('resource_page'), names.index('broken_link_building'))
        self.assertEqual([s.name for s in factory.create_all_in_run_order(['unlinked_brand_mention'])], ['unlinked_brand_mention'])
        with self.assertRaises(ValueError):
            factory.create_all_in_run_order(['buy_links'])


# ---------------------------------------------------------------- outreach
def packet_for(profile, opportunity, contact=None):
    opportunity.match = OpportunityMatcher().match(opportunity, profile)
    return OutreachPacketBuilder().build(opportunity, profile, contact or {'channel': 'email', 'route': 'editor@pub.example'})[0]


class OutreachSafetyTests(unittest.TestCase):
    def setUp(self):
        self.profile = target_profile()
        self.opportunity = inspected('https://pub.example/resources', article('Web performance resources', TOPIC_TEXT),
                                     self.profile)
        self.packet = packet_for(self.profile, self.opportunity)
        self.good = TemplateOutreachDraftWriter().write(self.packet)

    def test_template_draft_passes_every_rule(self):
        answer = OutreachDraftValidator().validate(dict(self.good), self.packet)
        self.assertIn(OPT_OUT_SENTENCE, answer['body'])
        self.assertIn('"Web performance resources"', answer['body'])
        self.assertEqual(answer['suggested_anchor'], 'Web performance guide')

    def assert_rejected(self, rule, **changes):
        with self.assertRaisesRegex(OutreachDraftRejected, rule):
            OutreachDraftValidator().validate({**self.good, **changes}, self.packet)

    def test_13_unsafe_outreach_is_rejected(self):
        body = self.good['body']
        self.assert_rejected('R3', body=body.replace('Hi,', 'Hi, our site gets 50,000 visitors a month.'))
        self.assert_rejected('R4', body=body.replace('Hi,', 'Hi, a dofollow link would be great.'))
        self.assert_rejected('R4', body=body.replace('Hi,', 'Hi, we can pay for a link exchange.'))
        self.assert_rejected('R5', body=body.replace('Hi,', 'Hi, as a long-time reader of your blog,'))
        self.assert_rejected('R6', suggested_anchor='best web performance consulting services')
        self.assert_rejected('R7', body=body.replace(OPT_OUT_SENTENCE, ''))
        self.assert_rejected('R8', claims=[{'text': 'made up', 'evidence_ids': ['ev_missing']}])
        self.assert_rejected('R9', suggested_resource_url='https://client.example/somewhere-else')
        self.assert_rejected('R2', body=body.replace('"Web performance resources"', 'your page').replace('pub.example', 'x'))

    def test_model_draft_is_validated_and_falls_back_to_the_template(self):
        bad = dict(self.good, body=self.good['body'].replace('Hi,', 'Hi, a dofollow backlink please.'))

        class Model:
            calls = 0

            def invoke(self, messages):
                Model.calls += 1
                return type('R', (), {'content': json.dumps(bad)})()
        writer = LlmOutreachDraftWriter(OffPageSkillWriter(model_factory=lambda tier, label, temperature=0: Model(), attempts=3))
        preparer = OutreachDraftPreparer(ContactRouteFinder(allow_personal=False), llm_writer=writer)
        draft = preparer.write(self.opportunity, self.packet, 'hash')
        self.assertEqual(Model.calls, 3)
        self.assertEqual(draft.writer, 'template')
        self.assertIn('R4', preparer.failures[0])

        class GoodModel:
            def invoke(self, messages):
                return type('R', (), {'content': json.dumps(self.answer)})()
        GoodModel.answer = self.good
        writer = LlmOutreachDraftWriter(OffPageSkillWriter(model_factory=lambda tier, label, temperature=0: GoodModel()))
        self.assertEqual(writer.write(self.packet)['body'], self.good['body'])
        self.assertTrue(writer.name.startswith('llm:'))

    def test_contact_routes_prefer_public_role_addresses_and_protect_personal_data(self):
        self.opportunity.page_signals['public_emails'] = ['jane.doe@pub.example', 'editor@pub.example']
        self.assertEqual(ContactRouteFinder(allow_personal=False).find(self.opportunity, context_for())['route'],
                         'editor@pub.example')
        self.opportunity.page_signals['public_emails'] = ['jane.doe@pub.example']
        web = FakeWeb({'https://pub.example/contact': (200, '<html><body><form></form></body></html>')})
        route = ContactRouteFinder(allow_personal=False).find(self.opportunity, context_for(web))
        self.assertEqual(route, {'channel': 'contact_form', 'route': 'https://pub.example/contact', 'source': 'contact page',
                                 'personal_data': False, 'evidence_url': 'https://pub.example/contact'})
        self.assertEqual(ContactRouteFinder(allow_personal=False).find(self.opportunity, context_for()), {})

    def test_14_one_draft_per_publisher_and_cooldown_after_contact(self):
        ledger = OutreachLedger(Path(tempfile.mkdtemp()) / 'ledger.json', now=Clock())
        first = inspected('https://pub.example/resources', article('Web performance resources', TOPIC_TEXT), self.profile)
        second = inspected('https://pub.example/links', article('Web performance links', TOPIC_TEXT), self.profile)
        for o, p in ((first, 0.9), (second, 0.8)):
            o.page_signals['public_emails'] = ['editor@pub.example']
            o.action, o.priority = ActionCategory.READY_FOR_OUTREACH, p
            o.match = OpportunityMatcher().match(o, self.profile)
        settings = OffPageSettings()
        drafted = OutreachDraftPreparer(ContactRouteFinder(allow_personal=False)).prepare(
            [first, second], self.profile, context_for(), ledger, settings)
        self.assertEqual(drafted, 1)
        self.assertIsNotNone(first.outreach)
        self.assertIsNone(second.outreach)
        self.assertIn('another opportunity on this publisher', second.action_reasons[-1])
        entry_id = ready_entry(ledger, domain='pub.example')
        ledger.approve(entry_id, 'Ada')
        OutreachExecutionGate(ledger, settings, SENDER_ENV).send(entry_id, OutboxFileOutreachSender(Path(tempfile.mkdtemp())),
                                                                 confirm=True)
        self.assertIn('contacted 0 day(s) ago', ledger.contact_block_reason('pub.example', settings))
        third = inspected('https://pub.example/other', article('Web performance tools', TOPIC_TEXT), self.profile)
        third.action, third.priority = ActionCategory.READY_FOR_OUTREACH, 0.9
        OutreachDraftPreparer(ContactRouteFinder(allow_personal=False)).prepare([third], self.profile, context_for(), ledger, settings)
        self.assertIsNone(third.outreach)
        self.assertIn('cooldown', third.action_reasons[-1])


class ApprovalGateTests(unittest.TestCase):
    def setUp(self):
        self.clock = Clock()
        self.dir = Path(tempfile.mkdtemp())
        self.ledger = OutreachLedger(self.dir / 'ledger.json', now=self.clock)
        self.entry_id = ready_entry(self.ledger)
        self.gate = OutreachExecutionGate(self.ledger, OffPageSettings(), SENDER_ENV)
        self.sender = OutboxFileOutreachSender(self.dir / 'outbox')

    def test_15_nothing_is_sent_without_approval_and_confirmation(self):
        self.assertEqual(self.ledger.entry(self.entry_id)['status'], 'outreach_prepared')
        with self.assertRaisesRegex(OutreachBlocked, 'G1'):
            self.gate.send(self.entry_id, self.sender, confirm=True)
        with self.assertRaises(LedgerTransitionError):
            self.ledger.transition(self.entry_id, OutreachStatus.OUTREACH_APPROVED, SYSTEM)   # the system cannot approve
        self.ledger.approve(self.entry_id, 'Ada')
        with self.assertRaisesRegex(OutreachBlocked, 'confirmation missing'):
            self.gate.send(self.entry_id, self.sender, confirm=False)
        self.ledger.entry(self.entry_id)['draft']['body'] += '\nP.S. edited by hand in ledger.json after approval'
        with self.assertRaisesRegex(OutreachBlocked, 'changed after approval'):
            self.gate.send(self.entry_id, self.sender, confirm=True)
        self.assertFalse((self.dir / 'outbox').exists())

    def test_15_editing_an_approved_draft_withdraws_the_approval(self):
        self.ledger.approve(self.entry_id, 'Ada')
        self.ledger.edit_draft(self.entry_id, 'Ada', body='Hi,\n\nRewritten.\n\nBest,\nAda Tester\n\n' + OPT_OUT_SENTENCE)
        self.assertEqual(self.ledger.entry(self.entry_id)['status'], 'outreach_prepared')
        self.assertIsNone(self.ledger.entry(self.entry_id)['approval'])
        self.ledger.approve(self.entry_id, 'Ada')
        self.gate.send(self.entry_id, self.sender, confirm=True)
        with self.assertRaises(LedgerTransitionError):
            self.ledger.edit_draft(self.entry_id, 'Ada', body='too late')

    def test_15_sender_identity_and_placeholders_are_required(self):
        entry_id = ready_entry(self.ledger, domain='other.example', route='editor@other.example', sender_name='[Your name]')
        self.ledger.approve(entry_id, 'Ada')
        reasons = OutreachExecutionGate(self.ledger, OffPageSettings(), {}).blocking_reasons(entry_id)
        self.assertTrue(any(r.startswith('G4: sender identity') for r in reasons))
        self.assertTrue(any('placeholder' in r for r in reasons))

    def test_15_approved_send_writes_an_outbox_message_and_follow_ups_are_limited(self):
        self.ledger.approve(self.entry_id, 'Ada')
        result = self.gate.send(self.entry_id, self.sender, confirm=True)
        message = Path(result['path']).read_text()
        self.assertIn('List-Unsubscribe', message)
        self.assertIn('1 Test Street', message)
        self.assertEqual(self.ledger.entry(self.entry_id)['status'], 'outreach_sent')
        with self.assertRaisesRegex(OutreachBlocked, 'F3'):
            self.gate.send(self.entry_id, self.sender, kind='follow_up', confirm=True)
        self.clock.value = '2026-11-15T10:00:00Z'
        self.gate.send(self.entry_id, self.sender, kind='follow_up', confirm=True)
        self.clock.value = '2026-11-30T10:00:00Z'
        with self.assertRaisesRegex(OutreachBlocked, 'F2'):
            self.gate.send(self.entry_id, self.sender, kind='follow_up', confirm=True)
        events = PlacementMonitor().close_unanswered(self.ledger, OffPageSettings())
        self.assertEqual(events[0]['to'], 'closed')

    def test_opt_out_suppresses_the_domain_and_address(self):
        self.ledger.approve(self.entry_id, 'Ada')
        self.gate.send(self.entry_id, self.sender, confirm=True)
        self.ledger.record_response(self.entry_id, 'opt_out', 'please stop')
        self.assertEqual(self.ledger.entry(self.entry_id)['status'], 'opted_out')
        self.assertTrue(self.ledger.is_suppressed_domain('pub.example'))
        self.assertTrue(self.ledger.is_suppressed_address('editor@pub.example'))
        self.assertEqual(self.ledger.contact_block_reason('pub.example', OffPageSettings()), 'pub.example opted out')

    def test_smtp_sending_is_opt_in(self):
        environment = {'SEO_OFFPAGE_SEND_ENABLED': '0', 'SEO_OFFPAGE_SMTP_HOST': 'smtp.example'}
        with mock.patch.dict('os.environ', environment), self.assertRaises(ConfigurationError):
            SmtpOutreachSender.from_env()


# ---------------------------------------------------------------- monitoring + measurement
class MonitoringTests(unittest.TestCase):
    def setUp(self):
        self.clock = Clock()
        self.ledger = OutreachLedger(Path(tempfile.mkdtemp()) / 'ledger.json', now=self.clock)
        self.entry_id = ready_entry(self.ledger)
        self.ledger.approve(self.entry_id, 'Ada')
        OutreachExecutionGate(self.ledger, OffPageSettings(), SENDER_ENV).send(
            self.entry_id, OutboxFileOutreachSender(Path(tempfile.mkdtemp())), confirm=True)
        self.ledger.record_response(self.entry_id, 'positive', 'will add it')
        self.ledger.report_placement(self.entry_id, 'https://pub.example/resources', 'https://client.example/web-performance-guide')
        self.web = FakeWeb()
        self.verifier = BacklinkVerifier(page_client(self.web), now=self.clock)

    def page_with_link(self, anchor='Web performance guide', rel='', context='A careful guide to fast sites.'):
        rel_attr = f' rel="{rel}"' if rel else ''
        return article('Resources', f'{context} <a href="https://client.example/web-performance-guide"{rel_attr}>{anchor}</a>'
                       ' is listed here.')

    def check(self):
        return PlacementMonitor().run(self.ledger, self.verifier, 'client.example', OffPageSettings())

    def status(self):
        return self.ledger.entry(self.entry_id)['status']

    def test_16_reported_link_is_verified_live(self):
        self.web.pages['https://pub.example/resources'] = (200, self.page_with_link())
        events = self.check()
        self.assertEqual(self.status(), 'placement_verified')
        self.assertEqual(events[0]['qualifies_as'], 'followed')
        observation = self.ledger.entry(self.entry_id)['observations'][-1]
        self.assertEqual(observation['anchor_text'], 'Web performance guide')
        self.assertFalse(observation['page_noindex'])

    def test_17_nofollow_and_sponsored_links_are_classified(self):
        self.web.pages['https://pub.example/resources'] = (200, self.page_with_link(rel='sponsored nofollow'))
        self.check()
        self.assertEqual(self.ledger.entry(self.entry_id)['observations'][-1]['qualifies_as'], 'sponsored')
        measurement = OffPagePerformanceReporter().report(self.ledger)
        self.assertEqual(measurement['backlinks']['link_qualification'], {'sponsored': 1})
        self.assertEqual(measurement['funnel']['placements_verified'], 1)
        self.web.pages['https://pub.example/resources'] = (200, self.page_with_link(rel='ugc'), {'x-robots-tag': 'noindex'})
        self.check()
        observation = self.ledger.entry(self.entry_id)['observations'][-1]
        self.assertEqual(observation['qualifies_as'], 'ugc')
        self.assertTrue(observation['page_noindex'])
        self.assertEqual(self.status(), 'placement_changed')

    def test_18_removed_link_is_marked_lost_and_one_failure_is_not_enough(self):
        self.web.pages['https://pub.example/resources'] = (200, self.page_with_link())
        self.check()
        self.web.pages['https://pub.example/resources'] = (503, '')
        self.check()
        self.assertEqual(self.status(), 'placement_verified')   # one failed request proves nothing
        self.web.pages['https://pub.example/resources'] = (200, self.page_with_link())
        self.check()
        self.web.pages['https://pub.example/resources'] = (200, article('Resources', 'The list was trimmed.'))
        self.check()
        self.assertEqual(self.status(), 'placement_lost')
        measurement = OffPagePerformanceReporter().report(self.ledger)
        self.assertEqual(measurement['backlinks']['lost_in_window'], [self.entry_id])
        self.web.pages['https://pub.example/resources'] = (200, self.page_with_link())
        self.check()
        self.assertEqual(self.status(), 'placement_verified')   # the link came back

    def test_anchor_and_context_changes_are_detected(self):
        self.web.pages['https://pub.example/resources'] = (200, self.page_with_link())
        self.check()
        self.web.pages['https://pub.example/resources'] = (200, self.page_with_link(anchor='click here'))
        events = self.check()
        self.assertEqual(self.status(), 'placement_changed')
        self.assertIn('anchor text', events[0]['note'])
        self.check()
        self.assertEqual(self.status(), 'placement_verified')

    def test_reported_link_not_found_stays_reported_and_prospects_never_count_as_acquired(self):
        self.web.pages['https://pub.example/resources'] = (200, article('Resources', 'No link yet.'))
        self.check()
        self.assertEqual(self.status(), 'placement_reported')
        self.assertEqual(OffPagePerformanceReporter().report(self.ledger)['funnel']['placements_verified'], 0)
        with self.assertRaises(LedgerTransitionError):
            self.ledger.transition(self.entry_id, OutreachStatus.PLACEMENT_VERIFIED, HUMAN)   # only a live check verifies

    def test_search_console_window_is_correlation_only_and_pending_until_complete(self):
        self.web.pages['https://pub.example/resources'] = (200, self.page_with_link())
        self.check()

        class Gsc:
            available = True
            calls = []

            def page_totals(self, url, start, end):
                Gsc.calls.append((start, end))
                return {'clicks': 10, 'impressions': 200}
        report = OffPagePerformanceReporter().report(self.ledger, gsc=Gsc())
        page = report['organic_search']['pages'][0]
        self.assertEqual(page['kind'], 'correlation_only')
        self.assertEqual(page['before'], {'clicks': 10, 'impressions': 200})
        self.assertIn('pending', page['after']['note'])
        self.assertEqual(Gsc.calls, [('2026-10-10', '2026-11-06')])


# ---------------------------------------------------------------- workflow (integration)
class WorkflowTests(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.reports = self.dir / 'seo_reports'
        shutil.copytree(FIXTURE, self.reports)
        (self.reports / 'keywords').mkdir()
        (self.reports / 'keywords' / 'keyword_map.json').write_text(json.dumps({
            'business': {'brand': 'Lakshay Goyal', 'site_type': 'personal', 'offering': 'software engineering portfolio',
                         'seed_topics': ['software engineering', 'web development'], 'competitors': []},
            'market': {'country': 'US', 'language_code': 'en'}, 'pages': {}}))
        body = ' '.join(['Software engineering and web development guides for engineers building web products.'] * 25)
        links = ''.join(f'<li><a href="https://tool{i}.example/">web development tool {i}</a></li>' for i in range(6))
        spam_links = ''.join(f'<a href="https://s{i}.example">cheap casino loans {i}</a>' for i in range(60))
        self.web = FakeWeb({
            'https://devlinks.example/resources': (200, article('Software engineering resources', body,
                                                                extra=f'<ul>{links}</ul><a href="mailto:editor@devlinks.example">mail</a>')),
            'https://mention.example/post': (200, article('Engineers to follow', 'I enjoy reading Lakshay Goyal. ' + body)),
            'https://mention.example/contact': (200, '<html><body><a href="mailto:hello@mention.example">hi</a></body></html>'),
            'https://spam.example/links': (200, article('Web development resources links', 'Buy a guest post today.',
                                                        extra=spam_links)),
        })
        for i in range(6):
            self.web.pages[f'https://tool{i}.example/'] = (200, '<html><body>ok</body></html>')
        self.search = FakeSearch({'resources': ['https://devlinks.example/resources', 'https://spam.example/links'],
                                  '"Lakshay Goyal"': ['https://mention.example/post']})
        self.model_calls = []

    def workflow(self, search=None, llm=None):
        return OffPageSeoWorkflow(page_client=page_client(self.web), web_search=search or self.search, backlinks=NoBacklinks(),
                                  hunter=None, search_console=None, analytics=None, llm_outreach_writer=llm,
                                  settings=OffPageSettings(), now=Clock())

    def counting_llm(self):
        calls = self.model_calls

        class CountingWriter:
            name = 'llm:fake'

            def write(self, packet):
                calls.append(packet['publisher']['domain'])
                return OutreachDraftValidator().validate(TemplateOutreachDraftWriter().write(packet), packet)
        return CountingWriter()

    def test_full_run_writes_reports_and_sends_nothing(self):
        state = self.workflow(llm=self.counting_llm()).run(self.reports)
        out = self.reports / 'offpage'
        summary = json.loads((out / 'summary.json').read_text())
        actions = {o.prospect_url: o.action.value for o in state['opportunities'] if o.prospect_url}
        self.assertEqual(actions['https://devlinks.example/resources'], 'ready_for_outreach')
        self.assertEqual(actions['https://mention.example/post'], 'ready_for_outreach')
        self.assertEqual(actions['https://spam.example/links'], 'rejected')
        self.assertEqual(summary['drafts_prepared'], 2)
        self.assertEqual(len(list((out / 'outreach').glob('*.json'))), 2)
        self.assertIn('competitor_backlink_gap', summary['unavailable_sources'])
        for name in ('opportunities.json', 'opportunities.csv', 'competitors.json', 'discovery.json', 'monitoring.json',
                     'measurement.json', 'summary.md', 'ledger.json'):
            self.assertTrue((out / name).exists(), name)
        self.assertFalse((out / 'outbox').exists())
        ledger = json.loads((out / 'ledger.json').read_text())
        self.assertEqual({e['status'] for e in ledger['entries'].values() if e['draft'] and e['draft']['channel'] == 'email'},
                         {'outreach_prepared'})
        self.assertFalse(any(e['sends'] for e in ledger['entries'].values()))
        opportunities = json.loads((out / 'opportunities.json').read_text())['opportunities']
        self.assertTrue(all(e['retrieved_at'] for o in opportunities for e in o['evidence'] if e['kind'] == 'observed'))

    def test_reports_hold_no_publisher_page_text_and_no_local_path(self):
        state = self.workflow().run(self.reports)
        out = self.reports / 'offpage'
        self.assertTrue(any(o.page_text for o in state['opportunities']))          # the run itself still has the text
        opportunities = json.loads((out / 'opportunities.json').read_text())['opportunities']
        self.assertTrue(opportunities)
        self.assertFalse(any('page_text' in opportunity for opportunity in opportunities))
        self.assertTrue(all(o['evidence'] and 'page_signals' in o for o in opportunities if o['prospect_url']))
        summary_text = (out / 'summary.json').read_text()
        self.assertEqual(json.loads(summary_text)['ledger']['path'], 'seo_reports/offpage/ledger.json')
        self.assertNotIn(str(self.dir), summary_text)
        self.assertEqual(state['ledger_path'], str(out / 'ledger.json'))           # the run keeps the real path

    def test_ledger_kept_outside_the_repository_is_named_by_file_name_only(self):
        private_ledger = Path(tempfile.mkdtemp()) / 'my_ledger.json'
        self.workflow().run(self.reports, ledger_path=private_ledger)
        summary_text = (self.reports / 'offpage' / 'summary.json').read_text()
        self.assertEqual(json.loads(summary_text)['ledger']['path'], '<outside the repository>/my_ledger.json')
        self.assertNotIn(str(private_ledger.parent), summary_text)

    def test_19_empty_search_results(self):
        state = self.workflow(search=FakeSearch()).run(self.reports)
        self.assertEqual(state['drafts_written'], 0)
        types = {o.type for o in state['opportunities']}
        self.assertTrue(types <= {OpportunityType.COMMUNITY_DISTRIBUTION, OpportunityType.PARTNERSHIP})
        self.assertTrue((self.reports / 'offpage' / 'summary.md').exists())

    def test_20_repeated_runs_have_no_duplicate_side_effects(self):
        first = self.workflow(llm=self.counting_llm()).run(self.reports)
        ledger_path = self.reports / 'offpage' / 'ledger.json'
        entry_id = next(o.id for o in first['opportunities'] if o.prospect_url == 'https://mention.example/post')
        ledger = OutreachLedger(ledger_path)
        ledger.approve(entry_id, 'Ada')
        ledger.save()
        approved_draft = json.loads(ledger_path.read_text())['entries'][entry_id]['draft']
        second = self.workflow(llm=self.counting_llm()).run(self.reports)
        self.assertEqual(sorted(o.id for o in first['opportunities']), sorted(o.id for o in second['opportunities']))
        self.assertEqual(set(second['ledger_changes']), {'unchanged'})
        self.assertEqual(len(self.model_calls), 2)   # drafts reused: no second model call for unchanged inputs
        entries = json.loads(ledger_path.read_text())['entries']
        self.assertEqual(len(entries), len(first['opportunities']))
        self.assertEqual(entries[entry_id]['status'], 'outreach_approved')
        self.assertEqual(entries[entry_id]['draft'], approved_draft)

    def test_monitoring_only_run(self):
        self.workflow().run(self.reports)
        ledger_path = self.reports / 'offpage' / 'ledger.json'
        ledger = OutreachLedger(ledger_path)
        entry_id = next(i for i, e in ledger.entries.items() if e['snapshot']['prospect_url'] == 'https://mention.example/post')
        ledger.report_placement(entry_id, 'https://mention.example/post')
        ledger.save()
        self.web.pages['https://mention.example/post'] = (200, article('Engineers', 'Read <a href="https://www.lakshaygoyal.in/">'
                                                                       'Lakshay Goyal</a>'))
        state = self.workflow().run_monitoring(self.reports)
        self.assertEqual(state['monitoring_events'][0]['to'], 'placement_verified')
        self.assertEqual(json.loads((self.reports / 'offpage' / 'measurement.json').read_text())['funnel']['placements_verified'], 1)


class PublishingTests(unittest.TestCase):
    def test_ledger_is_always_committed_and_pr_body_says_nothing_was_sent(self):
        self.assertEqual(commit_priority('seo_reports/offpage/ledger.json'), 0)
        self.assertEqual(commit_priority('seo_reports/offpage/outreach/opp_1.json'), 1)
        body = summary_markdown({'seo_reports/offpage/summary.json': '{}', 'seo_reports/offpage/outreach/opp_1.json': '{}'})
        self.assertIn('NOT sent', body)


# ---------------------------------------------------------------- regressions from the independent code review
class ReviewRegressionTests(unittest.TestCase):
    def setUp(self):
        self.profile = target_profile()
        self.clock = Clock()
        self.dir = Path(tempfile.mkdtemp())
        self.ledger = OutreachLedger(self.dir / 'ledger.json', now=self.clock)

    def test_unclosed_tag_inside_hidden_block_does_not_hide_the_rest_of_the_page(self):
        html = ('<html><body><div style="display:none"><p>hidden note</div>'
                '<a href="https://a.example/">one</a><a href="https://b.example/">two</a><a href="https://c.example/">3</a>'
                '<p>visible text</p></body></html>')
        document = parse_html_document(html, 'https://pub.example/')
        self.assertFalse(any(link.hidden for link in document.links))
        self.assertIn('visible text', document.text)
        self.assertNotIn('hidden note', document.text)

    def test_hidden_share_widget_links_are_not_a_spam_footprint(self):
        widget = ''.join(f'<a href="https://{h}/share?u=x">share</a>' for h in ('facebook.com', 'x.com', 'linkedin.com'))
        html = article('Web performance resources', TOPIC_TEXT, extra=f'<div hidden>{widget}</div>')
        opportunity = inspected('https://pub.example/resources', html, self.profile)
        self.assertEqual(opportunity.page_signals['hidden_external_links'], 0)
        evaluate_and_decide(opportunity, self.profile)
        self.assertNotEqual(opportunity.evaluation.risk.level, RiskLevel.CRITICAL)

    def tracked_placement(self, page_html):
        entry_id = ready_entry(self.ledger)
        self.ledger.report_placement(entry_id, 'https://pub.example/resources', 'https://client.example/web-performance-guide')
        web = FakeWeb({'https://pub.example/resources': (200, page_html)})
        return entry_id, web

    def run_monitor(self, web, domain='client.example', client=None):
        verifier = BacklinkVerifier(client or page_client(web), now=self.clock)
        return PlacementMonitor().run(self.ledger, verifier, domain, OffPageSettings())

    def test_unchecked_pages_never_count_as_failed_checks(self):
        link = article('R', '<a href="https://client.example/web-performance-guide">guide</a>')
        entry_id, web = self.tracked_placement(link)
        self.run_monitor(web)
        self.assertEqual(self.ledger.entry(entry_id)['status'], 'placement_verified')
        offline = PublicWebPageClient(get=web, cache=JsonFileCache(tempfile.mkdtemp(), enabled=False), host_delay=0, enabled=False)
        for _ in range(3):
            self.run_monitor(web, client=offline)
        self.assertEqual(self.ledger.entry(entry_id)['status'], 'placement_verified')
        self.assertEqual(self.ledger.entry(entry_id)['consecutive_failed_checks'], 0)

    def test_unknown_client_domain_never_verifies_relative_links(self):
        entry_id, web = self.tracked_placement(article('R', '<a href="/local">internal</a> <a href="mailto:a@b.c">m</a>'))
        events = self.run_monitor(web, domain=None)
        self.assertEqual(self.ledger.entry(entry_id)['status'], 'placement_reported')
        self.assertIn('client domain unknown', events[0]['note'])

    def test_hidden_link_is_not_an_acquired_backlink(self):
        entry_id, web = self.tracked_placement(
            article('R', '<span style="display:none"><a href="https://client.example/web-performance-guide">g</a></span>'))
        self.run_monitor(web)
        self.assertEqual(self.ledger.entry(entry_id)['status'], 'placement_reported')
        self.assertIn('hidden', self.ledger.entry(entry_id)['observations'][-1]['error'])

    def test_link_to_another_client_page_is_flagged(self):
        entry_id, web = self.tracked_placement(article('R', '<a href="https://client.example/">home</a>'))
        events = self.run_monitor(web)
        self.assertFalse(self.ledger.entry(entry_id)['observations'][-1]['target_matches'])
        self.assertIn('not the expected page', events[0]['note'])

    def test_robots_server_error_means_disallow_all_and_private_addresses_are_refused(self):
        class Web(FakeWeb):
            def __call__(self, method, url):
                if url.endswith('/robots.txt'):
                    self.requests.append((method, url))
                    return 503, url, {}, ''
                return super().__call__(method, url)
        web = Web({'https://pub.example/page': (200, '<html></html>')})
        client = page_client(web)
        page = client.fetch('https://pub.example/page')
        self.assertTrue(page.skipped)
        self.assertEqual(page.error, 'disallowed by robots.txt')
        for url in ('http://127.0.0.1/admin', 'http://169.254.169.254/latest/meta-data', 'http://localhost:8080/',
                    'http://[::1]/', 'http://10.0.0.5/'):
            self.assertTrue(client.fetch(url).skipped, url)
            self.assertIsNone(client.link_status(url)['status'], url)
        self.assertEqual([u for _, u in web.requests if 'pub.example' not in u], [])

    def test_a_foreign_ledger_file_is_never_overwritten(self):
        path = self.dir / 'other.json'
        path.write_text(json.dumps({'entries': {'x': {}}}))
        with self.assertRaises(LedgerTransitionError):
            OutreachLedger(path)
        self.assertEqual(json.loads(path.read_text()), {'entries': {'x': {}}})

    def test_human_edited_and_waiting_drafts_survive_a_rerun(self):
        entry_id = ready_entry(self.ledger)
        self.ledger.edit_draft(entry_id, 'Ada', body='Hi,\n\nMy own words.\n\nAda\n\n' + OPT_OUT_SENTENCE)
        rerun = Opportunity(type=OpportunityType.RESOURCE_PAGE, prospect_domain='pub.example',
                            prospect_url='https://pub.example/resources', title='Resources', rationale='fits', sources=['t'])
        rerun.action = ActionCategory.READY_FOR_OUTREACH
        rerun.outreach = OutreachDraft(opportunity_id=rerun.id, channel='email', contact_route='editor@pub.example',
                                       subject='new', body='regenerated', suggested_resource_url=None,
                                       suggested_anchor=None, packet_hash='h2')
        self.ledger.upsert_opportunity(rerun)
        self.assertIn('My own words', self.ledger.entry(entry_id)['draft']['body'])
        self.assertEqual(self.ledger.existing_draft(entry_id, 'any-new-hash').body, self.ledger.entry(entry_id)['draft']['body'])
        rerun.outreach = None   # this run it only waits (sibling first / budget / cooldown)
        self.ledger.upsert_opportunity(rerun)
        self.assertEqual(self.ledger.entry(entry_id)['status'], 'outreach_prepared')
        self.assertIn('My own words', self.ledger.entry(entry_id)['draft']['body'])

    def test_opt_out_after_a_placement_suppresses_but_keeps_monitoring(self):
        entry_id = ready_entry(self.ledger)
        self.ledger.report_placement(entry_id, 'https://pub.example/resources')
        self.ledger.record_response(entry_id, 'opt_out', 'no more emails')
        self.assertEqual(self.ledger.entry(entry_id)['status'], 'placement_reported')
        self.assertTrue(self.ledger.is_suppressed_domain('pub.example'))

    def test_unreadable_contact_time_fails_closed(self):
        entry_id = ready_entry(self.ledger)
        self.ledger.approve(entry_id, 'Ada')
        OutreachExecutionGate(self.ledger, OffPageSettings(), SENDER_ENV).send(
            entry_id, OutboxFileOutreachSender(self.dir / 'outbox'), confirm=True)
        self.ledger.entry(entry_id)['sends'][0]['at'] = 'yesterday-ish'
        self.assertIn('unreadable', self.ledger.contact_block_reason('pub.example', OffPageSettings()))

    def test_interrupted_send_blocks_a_second_send(self):
        entry_id = ready_entry(self.ledger)
        self.ledger.approve(entry_id, 'Ada')

        class CrashingSender:
            def send(self, **fields):
                raise ConnectionError('connection dropped after DATA')
        gate = OutreachExecutionGate(self.ledger, OffPageSettings(), SENDER_ENV)
        with self.assertRaises(ConnectionError):
            gate.send(entry_id, CrashingSender(), confirm=True)
        reloaded = OutreachLedger(self.dir / 'ledger.json', now=self.clock)   # what the next CLI call sees
        self.assertIn('pending_send', reloaded.entry(entry_id))
        with self.assertRaisesRegex(OutreachBlocked, 'G6'):
            OutreachExecutionGate(reloaded, OffPageSettings(), SENDER_ENV).send(
                entry_id, OutboxFileOutreachSender(self.dir / 'outbox'), confirm=True)

    def test_smtp_verifies_the_server_certificate(self):
        seen = {}

        class FakeSmtp:
            def __init__(self, host, port, timeout):
                pass

            def __enter__(self):
                return self

            def __exit__(self, *exc):
                return False

            def starttls(self, context=None):
                seen['context'] = context

            def login(self, user, password):
                pass

            def send_message(self, message):
                seen['to'] = message['To']
        SmtpOutreachSender('smtp.example', 587, 'u', 'p', smtp_factory=FakeSmtp).send(
            to='editor@pub.example', subject='s', body='b', from_name='Ada', from_address='ada@example.com',
            postal_address='1 Test St', reference='opp_1')
        self.assertEqual(seen['context'].verify_mode, __import__('ssl').CERT_REQUIRED)

    def test_number_check_compares_whole_numbers_not_substrings(self):
        opportunity = inspected('https://pub.example/resources', article('Web performance resources', TOPIC_TEXT),
                                self.profile)
        opportunity.evidence.append(Evidence('t', EvidenceKind.OBSERVED, 'the page lists 100 tools'))
        packet = packet_for(self.profile, opportunity)
        good = TemplateOutreachDraftWriter().write(packet)
        with self.assertRaisesRegex(OutreachDraftRejected, 'R3'):
            OutreachDraftValidator().validate({**good, 'body': good['body'].replace('Hi,', 'Hi, I have 10 years here.')}, packet)

    def test_gap_opportunity_id_does_not_depend_on_the_page_lookup(self):
        domain_only = Opportunity(type=OpportunityType.COMPETITOR_BACKLINK_GAP, prospect_domain='both.example',
                                  prospect_url=None, title=None, rationale='')
        with_page = Opportunity(type=OpportunityType.COMPETITOR_BACKLINK_GAP, prospect_domain='both.example',
                                prospect_url='https://both.example/perf?gclid=1', title=None, rationale='')
        self.assertEqual(domain_only.id, with_page.id)
        a = Opportunity(type=OpportunityType.RESOURCE_PAGE, prospect_domain='p.example',
                        prospect_url='https://p.example/r?b=2&a=1&fbclid=z', title=None, rationale='')
        b = Opportunity(type=OpportunityType.RESOURCE_PAGE, prospect_domain='p.example',
                        prospect_url='https://p.example/r?a=1&b=2', title=None, rationale='')
        self.assertEqual(a.id, b.id)

    def test_one_malformed_provider_value_does_not_stop_evaluation(self):
        opportunity = inspected('https://pub.example/resources', article('Web performance resources', TOPIC_TEXT), self.profile)
        opportunity.provider_metrics = {'backlinks_spam_score': 'n/a', 'domain_rank': True}
        evaluate_and_decide(opportunity, self.profile)
        self.assertIn('link_profile_quality', opportunity.evaluation.missing_data)
        self.assertIn('organic_visibility', opportunity.evaluation.missing_data)


class WorkflowStepTests(unittest.TestCase):
    """Each step method of OffPageSeoWorkflow runs on its own with the state keys it reads (no graph needed)."""

    class BrokenStrategy:
        name = 'broken'

        def discover(self, profile, competitors, context):
            raise RuntimeError('provider down')

    class OneOpportunityStrategy:
        name = 'one'

        def discover(self, profile, competitors, context):
            return [Opportunity(type=OpportunityType.RESOURCE_PAGE, prospect_domain='pub.example',
                                prospect_url='https://pub.example/resources', title='R', rationale='r', sources=['one'])]

    class RaisingMatcher:
        def match(self, opportunity, profile):
            raise ValueError('no pages')

    def test_discover_records_a_failing_strategy_and_runs_the_others(self):
        workflow = OffPageSeoWorkflow(component_factory=object(),
                                      strategies=[self.BrokenStrategy(), self.OneOpportunityStrategy()])
        update = workflow.discover_opportunities({'profile': target_profile(), 'competitors': [], 'context': None,
                                                  'errors': ['earlier error']})
        self.assertEqual([o.prospect_domain for o in update['opportunities']], ['pub.example'])
        self.assertEqual(update['errors'], ['earlier error', 'broken: RuntimeError: provider down'])

    def test_prioritize_sends_an_opportunity_that_cannot_be_matched_to_manual_review(self):
        workflow = OffPageSeoWorkflow(component_factory=object(), settings=OffPageSettings())
        workflow.matcher = self.RaisingMatcher()
        opportunity = self.OneOpportunityStrategy().discover(None, [], None)[0]
        update = workflow.prioritize_opportunities({'profile': target_profile(), 'opportunities': [opportunity]})
        self.assertEqual(opportunity.action, ActionCategory.MANUAL_REVIEW)
        self.assertEqual(opportunity.action_reasons, ['could not be prioritised: ValueError: no pages'])
        self.assertEqual(update['errors'], ['prioritize ' + opportunity.id + ': ValueError: no pages'])

    def test_discovery_report_lists_searches_unavailable_sources_and_budgets_used(self):
        context = context_for(search=FakeSearch({'resources': ['https://pub.example/resources']}))
        context.search('web performance resources')
        context.mark_unavailable('competitor_backlink_gap', 'no backlinks subscription')
        report = context.discovery_report()
        self.assertEqual([(s['query'], s['results']) for s in report['searches']], [('web performance resources', 1)])
        self.assertEqual(report['unavailable'], {'competitor_backlink_gap': 'no backlinks subscription'})
        self.assertEqual(report['budgets_used'], {'search_queries': 1, 'page_fetches': 0, 'link_checks': 0})


if __name__ == '__main__':
    unittest.main()
