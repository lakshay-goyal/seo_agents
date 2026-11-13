"""Keyword research workflow: page loop stop conditions, feedback to the generator, end-to-end outputs.
Fake toolkit / generator / judge implement the contracts.py Protocols; no network, no model."""

from contextlib import redirect_stdout
import csv
import io
import json
import os
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from seo_agents.keyword_research.keyword_domain_models import (KEYWORD_RESEARCH_SCHEMA_VERSION, BusinessProfile,
                                                               Decision, Intent, JudgeVerdict, KeywordCandidate,
                                                               KeywordEvidence, KeywordKind, Metric, PageBrief,
                                                               Provenance, RejectionCode, ResearchTargets, Source, Tail)
from seo_agents.keyword_research.keyword_research_nodes.expand_keyword_candidates_node import ExpandKeywordCandidatesNode
from seo_agents.keyword_research.keyword_research_nodes.finish_page_loop_node import FinishPageLoopNode
from seo_agents.keyword_research.keyword_research_settings import KeywordResearchConfigError
from seo_agents.keyword_research.keyword_research_state import needs_for
from seo_agents.keyword_research.keyword_research_workflow import KeywordResearchWorkflow

FIXTURE = Path(__file__).parent / 'fixtures' / 'onpage' / 'vite-spa' / 'seo_reports'
HOME, ABOUT = 'p_42099b4af0', 'p_69bbc6be2c'
PROV = Provenance(provider='dataforseo', endpoint='fake', retrieved_at='2026-11-03T00:00:00+00:00')


def cand(keyword, kind=KeywordKind.SECONDARY, source=Source.LLM_SEED, **kw):
    tail = Tail.SHORT if len(keyword.split()) < 3 else Tail.LONG
    return KeywordCandidate(keyword=keyword, page_id='', kind=kind, source=source, tail=tail, **kw)


class FakeToolkit:
    def __init__(self, providers=('dataforseo',), competitor=True):
        self.providers, self.competitor = list(providers), competitor
        self.enriched = []

    def available_providers(self):
        return self.providers

    def enrich(self, keywords, market, *, page=None):
        self.enriched += keywords
        out = {}
        for k in keywords:
            metrics = {} if 'unknown' in k or not self.providers else {'search_volume': Metric(320, PROV),
                                                                         'keyword_difficulty': Metric(12, PROV)}
            out[k] = KeywordEvidence(keyword=k, metrics=metrics)
        return out

    def expand(self, seeds, market, *, limit=50):
        return []

    def questions(self, seeds, market, *, limit=30):
        return []

    def serp(self, keyword, market):
        return None

    def competitor_urls(self, keywords, market, *, own_domain, limit=5):
        return ['https://rival.example/portfolio'] if self.competitor else []

    def competitor_keywords(self, url, market, *, limit=100):
        return [cand('software engineer portfolio examples', source=Source.COMPETITOR_REVERSE)]

    def page_queries(self, page_url, market):
        return []

    def compare_trends(self, keywords, market):
        return {k: {'trend_direction': 'stable', 'region_interest': [{'region': 'California', 'value': 100}]} for k in keywords}


class ScriptedGenerator:
    """Returns script[iteration] (or `default(iteration)`) and records what each call received."""

    def __init__(self, script=None, default=None):
        self.script, self.default, self.calls = script or {}, default, []

    def profile_business(self, site_packet, market):
        return BusinessProfile(brand='Lakshay Goyal', site_type='personal', offering='software engineering portfolio',
                               seed_topics=['software engineer'], market=market)

    def generate(self, page, business, *, needs, competitor_keywords, accepted, rejected, iteration, limit):
        self.calls.append({'page': page.page_id, 'needs': dict(needs), 'iteration': iteration,
                           'rejected': [(r.candidate.keyword, [c.value for c in r.verdict.rejection_codes]) for r in rejected],
                           'accepted': [r.candidate.keyword for r in accepted],
                           'competitor_keywords': [c.keyword for c in competitor_keywords]})
        if iteration in self.script:
            return list(self.script[iteration])
        return list(self.default(iteration)) if self.default else []


class RuleJudge:
    """'bad' -> REJECT low_volume; '/needs-data' metrics missing -> REVIEW; else ACCEPT while the slot has room."""

    mode = 'heuristic-no-jev'

    def __init__(self, same=0.9):
        self.same, self.pairs = same, []

    def judge(self, page, business, candidates, evidence, *, accepted, targets):
        taken = {k: 0 for k in KeywordKind}
        for record in accepted:
            taken[record.verdict.assigned_kind] += 1
        limits = {KeywordKind.PRIMARY: targets.primary, KeywordKind.SECONDARY: targets.secondary,
                  KeywordKind.QUESTION: targets.question, KeywordKind.CONVERSATIONAL: targets.conversational}
        out = []
        for c in candidates:
            ev = evidence.get(c.keyword)
            if 'bad' in c.keyword:
                out.append(JudgeVerdict(c.keyword, c.page_id, Decision.REJECT, None, {'volume': 0.0}, {},
                                        [RejectionCode.LOW_VOLUME], ['search volume 0 is below the minimum of 10']))
            elif ev is None or ev.value('search_volume') is None:
                out.append(JudgeVerdict(c.keyword, c.page_id, Decision.REVIEW, None, {'volume': None}, {},
                                        [RejectionCode.MISSING_DATA], ['search volume unknown']))
            elif taken[c.kind] >= limits[c.kind]:
                out.append(JudgeVerdict(c.keyword, c.page_id, Decision.REJECT, 60.0, {'volume': 0.8}, {},
                                        [RejectionCode.QUOTA_FULL], ['page already has enough ' + c.kind.value]))
            else:
                taken[c.kind] += 1
                out.append(JudgeVerdict(c.keyword, c.page_id, Decision.ACCEPT, 70.0, {'volume': 0.8, 'relevance': 0.9},
                                        {'user_intent': {'value': 'commercial'}, 'journey_stage': 'consideration'},
                                        assigned_kind=c.kind, reasons=['fits the page']))
        return out

    def same_intent(self, pairs, evidence):
        self.pairs += pairs
        return {p: self.same for p in pairs}


SMALL = ResearchTargets(primary=1, secondary=1, question=0, conversational=0, short_tail=0, max_iterations=5,
                        candidates_per_iteration=10)


def run(generator, *, toolkit=None, judge=None, targets=SMALL, pages=(HOME,), out=None, **kw):
    workflow = KeywordResearchWorkflow(toolkit or FakeToolkit(competitor=False), generator, judge or RuleJudge(),
                                       targets=targets, concurrency=2)
    with redirect_stdout(io.StringIO()):
        return workflow.run(FIXTURE, out_dir=out, only_pages=list(pages), **kw)


class PageLoopTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.out = self.tmp.name

    def tearDown(self):
        self.tmp.cleanup()

    def test_stops_when_quota_met_and_feeds_rejections_back(self):
        generator = ScriptedGenerator({
            1: [cand('software engineer portfolio', KeywordKind.PRIMARY), cand('bad cheap portfolio template')],
            2: [cand('react developer portfolio site')],
            3: [cand('never asked keyword here')]})
        state = run(generator, out=self.out)
        result = state['page_results'][HOME]
        self.assertEqual(result['stop_reason'], 'quota_met')
        self.assertEqual(result['iterations'], 2)
        self.assertEqual(len(generator.calls), 2)
        second = generator.calls[1]
        self.assertIn(('bad cheap portfolio template', ['low_volume']), second['rejected'])
        self.assertEqual(second['needs']['primary'], 0)
        self.assertEqual(second['needs']['secondary'], 1)
        self.assertIn('software engineer portfolio', second['accepted'])
        plan = state['mapping'].plans[HOME]
        self.assertEqual(plan.primary, 'software engineer portfolio')
        self.assertEqual(plan.secondary, ['react developer portfolio site'])
        self.assertEqual(plan.status, 'complete')
        self.assertEqual(plan.intent, Intent.COMMERCIAL)
        self.assertEqual(plan.journey_stage, 'consideration')

    def test_stops_at_max_iterations(self):
        generator = ScriptedGenerator(default=lambda i: [cand(f'bad keyword number {i}')])
        targets = ResearchTargets(primary=1, secondary=1, question=0, conversational=0, max_iterations=3,
                                  candidates_per_iteration=5)
        state = run(generator, targets=targets, out=self.out)
        result = state['page_results'][HOME]
        self.assertEqual((result['stop_reason'], result['iterations']), ('max_iterations', 3))
        self.assertEqual(state['mapping'].plans[HOME].status, 'partial')
        # rejections accumulate across iterations and all reach the generator
        self.assertEqual(len(generator.calls[2]['rejected']), 2)

    def test_stops_when_nothing_new(self):
        generator = ScriptedGenerator(default=lambda i: [cand('bad repeated keyword idea')])
        state = run(generator, out=self.out)
        result = state['page_results'][HOME]
        self.assertEqual((result['stop_reason'], result['iterations']), ('no_new_candidates', 2))

    def test_needs_ignore_rejected_and_review(self):
        self.assertEqual(needs_for(SMALL, []), {'primary': 1, 'secondary': 1, 'question': 0, 'conversational': 0,
                                                'short_tail': 0})

    def test_refuses_without_openrouter_key(self):
        with patch.dict(os.environ, {}, clear=True):
            with self.assertRaises(KeywordResearchConfigError):
                KeywordResearchWorkflow(FakeToolkit(), None, RuleJudge()).run(FIXTURE, out_dir=self.out)


class EndToEndTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.out = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_outputs_hold_every_candidate_with_reasons(self):
        generator = ScriptedGenerator({1: [cand('software engineer portfolio', KeywordKind.PRIMARY),
                                           cand('bad cheap portfolio template'),
                                           cand('unknown metric keyword idea')]})
        state = run(generator, toolkit=FakeToolkit(competitor=True), pages=(HOME, ABOUT), out=str(self.out),
                    competitors=['https://www.rival.example/'])
        self.assertIn('rival.example', state['business'].competitors)
        with open(self.out / 'keyword_research.csv', encoding='utf-8') as stream:
            rows = list(csv.DictReader(stream))
        keywords = {(r['page_id'], r['keyword']) for r in rows}
        self.assertIn((HOME, 'bad cheap portfolio template'), keywords)
        self.assertIn((HOME, 'software engineer portfolio examples'), keywords)   # reverse research candidate
        bad = next(r for r in rows if r['keyword'] == 'bad cheap portfolio template' and r['page_id'] == HOME)
        self.assertEqual((bad['decision'], bad['final_status'], bad['filter_stage']), ('reject', 'rejected', 'gate'))
        self.assertEqual(bad['rejection_codes'], 'low_volume')
        self.assertIn('below the minimum', bad['rejection_reasons'])
        unknown = next(r for r in rows if r['keyword'] == 'unknown metric keyword idea' and r['page_id'] == HOME)
        self.assertEqual((unknown['search_volume'], unknown['keyword_difficulty'], unknown['cpc']), ('', '', ''))
        self.assertEqual(unknown['decision'], 'review')
        reverse = next(r for r in rows if r['keyword'] == 'software engineer portfolio examples' and r['page_id'] == HOME)
        self.assertEqual((reverse['source'], reverse['competitor_url']), ('competitor-reverse', 'https://rival.example/portfolio'))
        self.assertEqual(reverse['top_regions'], 'California')
        self.assertIn('factor_volume', rows[0])
        # the same primary proposed for two pages: one page keeps it, the other is told which page owns it
        primaries = [r for r in rows if r['keyword'] == 'software engineer portfolio']
        self.assertEqual(sorted(r['final_status'] for r in primaries), ['primary', 'rejected'])
        loser = next(r for r in primaries if r['final_status'] == 'rejected')
        self.assertEqual(loser['filter_stage'], 'mapping')
        self.assertIn('cannibalization', loser['rejection_codes'])
        self.assertTrue(loser['mapped_page_url'])
        self.assertIn(loser['mapped_page_url'], loser['rejection_reasons'])

        data = json.loads((self.out / 'keyword_map.json').read_text())
        self.assertEqual(data['schema'], KEYWORD_RESEARCH_SCHEMA_VERSION)
        self.assertEqual(set(data), {'schema', 'market', 'business', 'generated_at', 'filters', 'pages'})
        self.assertEqual(set(data['pages']), {HOME, ABOUT})
        plan = data['pages'][HOME]
        for key in ('primary', 'secondary', 'questions', 'conversational', 'short_tail', 'intent', 'journey_stage', 'cluster',
                    'competitor_urls', 'content_gaps', 'status', 'url'):
            self.assertIn(key, plan)
        self.assertEqual(plan['competitor_urls'], ['https://rival.example/portfolio'])
        self.assertEqual(data['market']['country'], 'US')
        summary = json.loads((self.out / 'summary.json').read_text())
        self.assertEqual(summary['jev_mode'], 'heuristic-no-jev')
        self.assertEqual(summary['candidates'], len(rows))
        self.assertTrue((self.out / 'pages' / (HOME + '.json')).exists())
        self.assertTrue((self.out / 'summary.md').read_text().startswith('# Keyword research summary'))

    def test_optional_capabilities_of_plain_components(self):
        workflow = KeywordResearchWorkflow(FakeToolkit(), ScriptedGenerator(), RuleJudge())
        # ScriptedGenerator is a plain KeywordGenerator: no research context, no last_meta, no costs
        self.assertEqual(workflow.components.generator_extras(competitor_evidence={}, site_pages=[]), {})
        self.assertEqual(workflow.components.jev_mode(), 'heuristic-no-jev')   # RuleJudge.mode (ReportsJevMode)
        self.assertEqual(workflow.components.judge_filters(), {})
        self.assertEqual(workflow.components.costs(), {})

    def test_degraded_mode_without_providers(self):
        generator = ScriptedGenerator({1: [cand('software engineer portfolio', KeywordKind.PRIMARY)]})
        state = run(generator, toolkit=FakeToolkit(providers=(), competitor=False), out=str(self.out))
        summary = state['written']['summary']
        self.assertTrue(summary['degraded'])
        self.assertIn('DEGRADED', (self.out / 'summary.md').read_text())
        self.assertEqual(summary['final_status'], {'review': 1})


LONG = 'x' * 250


class RaisingToolkit(FakeToolkit):
    """Every provider call fails (competitor_keywords only for the first URL)."""

    def enrich(self, keywords, market, *, page=None):
        raise ValueError('enrich down ' + LONG)

    def expand(self, seeds, market, *, limit=50):
        raise RuntimeError('expand down')

    def questions(self, seeds, market, *, limit=30):
        raise KeyError('questions')

    def competitor_urls(self, keywords, market, *, own_domain, limit=5):
        return ['https://a.example/x', 'https://b.example/y']

    def competitor_keywords(self, url, market, *, limit=100):
        if url.startswith('https://a.'):
            raise TimeoutError('slow ' + url)
        return [cand('software engineer portfolio examples', source=Source.COMPETITOR_REVERSE)]

    def page_queries(self, page_url, market):
        raise ConnectionError('gsc down')

    def compare_trends(self, keywords, market):
        raise OSError('trends down ' + LONG)


class NoCompetitorUrls(RaisingToolkit):
    def competitor_urls(self, keywords, market, *, own_domain, limit=5):
        raise ValueError('serp down')


class ProviderErrorTests(unittest.TestCase):
    """Provider failures are recorded with a fixed '<label>: <Type>: <message[:200]>' format, never fatal."""

    TARGETS = ResearchTargets(primary=1, secondary=1, question=1, conversational=0, short_tail=0, max_iterations=2,
                              candidates_per_iteration=10)

    def errors_for(self, toolkit):
        generator = ScriptedGenerator({1: [cand('software engineer portfolio', KeywordKind.PRIMARY)]})
        with tempfile.TemporaryDirectory() as out:
            state = run(generator, toolkit=toolkit, targets=self.TARGETS, out=out)
        return state['competitors'][HOME]['errors'], state['written']['summary']['page_errors'][HOME], state

    def test_error_strings_are_pinned(self):
        enrich = 'enrich down ' + LONG
        trends = 'trends down ' + LONG
        competitor, page, state = self.errors_for(RaisingToolkit())
        discovery = ['competitor_keywords https://a.example/x: TimeoutError: slow https://a.example/x',
                     'page_queries: ConnectionError: gsc down',
                     'enrich competitor keywords: ValueError: ' + enrich[:200]]
        loop = ['expand: RuntimeError: expand down', "questions: KeyError: 'questions'",
                'enrich: ValueError: ' + enrich[:200], 'compare_trends: OSError: ' + trends[:200]]
        self.assertEqual(competitor, discovery)
        self.assertEqual(page, discovery + loop + loop[:2])
        self.assertEqual([c.keyword for c in state['competitors'][HOME]['keywords']],
                         ['software engineer portfolio examples'])   # the second URL still counts

        competitor, page, _ = self.errors_for(NoCompetitorUrls())
        discovery = ['competitor_urls: ValueError: serp down', 'page_queries: ConnectionError: gsc down']
        self.assertEqual(competitor, discovery)
        self.assertEqual(page, discovery + loop + loop[:2])


class ExpandingToolkit(FakeToolkit):
    def expand(self, seeds, market, *, limit=50):
        self.expand_call = (list(seeds), limit)
        return [cand('cooking recipes'), cand('react portfolio projects')]


class NodeTests(unittest.TestCase):
    """Nodes run on their own: each receives only its collaborators, so no workflow or graph is needed."""

    PAGE = PageBrief(page_id='p1', url='/portfolio', absolute_url='https://example.com/portfolio', page_type='home',
                     title='Software engineer portfolio', description=None, headings=['React projects'], copy=[], images=[])

    def test_wiring_both_graphs_builds_no_component(self):
        class FactoryThatMustNotBeUsed:
            def __getattr__(self, name):
                raise AssertionError('a component was built while wiring the graphs: ' + name)
        workflow = KeywordResearchWorkflow(component_factory=FactoryThatMustNotBeUsed())
        workflow.build_graph()
        workflow.build_page_loop()

    def test_expand_fills_the_batch_with_the_most_relevant_pool_items(self):
        toolkit = ExpandingToolkit()
        node = ExpandKeywordCandidatesNode(SimpleNamespace(toolkit=toolkit), expand_limit=7, question_limit=3)
        targets = ResearchTargets(primary=1, secondary=1, question=0, conversational=0, short_tail=0, max_iterations=5,
                                  candidates_per_iteration=1)
        update = node({'page': self.PAGE, 'market': None, 'needs': needs_for(targets, []), 'iteration': 2,
                       'targets': targets, 'seeds': ['software engineer portfolio'], 'batch': [], 'pool': [], 'seen': set(),
                       'fresh_accepts': []})
        self.assertEqual(toolkit.expand_call, (['software engineer portfolio'], 7))
        self.assertEqual([(c.keyword, c.page_id, c.iteration) for c in update['batch']],
                         [('react portfolio projects', 'p1', 2)])
        self.assertEqual([c.keyword for c in update['pool']], ['cooking recipes'])

    def test_finish_records_never_judged_pool_items_as_unevaluated(self):
        update = FinishPageLoopNode()({'targets': SMALL, 'records': [], 'iteration': 1, 'batch': [],
                                       'pool': [cand('react developer portfolio site')]})
        self.assertEqual(update['stop_reason'], 'no_new_candidates')
        self.assertEqual(update['pool'], [])
        self.assertEqual([(r.candidate.keyword, r.final_status) for r in update['records']],
                         [('react developer portfolio site', 'unevaluated')])


if __name__ == '__main__':
    unittest.main()
