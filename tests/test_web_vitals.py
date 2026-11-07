"""Web Vitals in the technical SEO pipeline: thresholds, Lighthouse 12/13 parsing, CrUX / PSI clients, budgets,
before/after history, the performance check's diagnosis, the browser probe and the pipeline wiring.

Offline except BrowserProbeIntegrationTest, which drives a real headless Chromium against a local page (skipped when
Playwright's Chromium is not installed). Scenario numbers (S1..S28) refer to the task's required test list.
"""

import copy
import functools
import http.server
import json
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

import httpx

from seo_agents.codebase_exploration.live_site_measurement import lighthouse_audit
from seo_agents.codebase_exploration.live_site_measurement.lighthouse_report_parsing import parse_report
from seo_agents.codebase_exploration.site_model.issue_ranking import _performance_issues
from seo_agents.codebase_exploration.site_model.site_model_assembly.performance_budget_evaluation import evaluate_budgets
from seo_agents.codebase_exploration.site_model.site_model_assembly.performance_history import (HISTORY_FILE, compare_page,
                                                                                               history_entry, lab_verdict,
                                                                                               load_previous_history,
                                                                                               updated_history)
from seo_agents.codebase_exploration.site_model.site_model_assembly.web_vitals_site_summary import attach_web_vitals_analysis
from seo_agents.external_service_clients.keyword_data_apis.cached_http_transport import HttpTransport
from seo_agents.external_service_clients.web_performance_apis.chrome_ux_report_client import ChromeUxReportClient
from seo_agents.external_service_clients.web_performance_apis.pagespeed_insights_client import PageSpeedInsightsClient
from seo_agents.report_publishing.commit_budget_planner import commit_priority
from seo_agents.seo_optimization.technical_seo_checks.media_technical_check import check_media_technical
from seo_agents.seo_optimization.technical_seo_checks.performance_check import check_performance
from seo_agents.shared.config.performance_budgets import load_performance_budgets
from seo_agents.shared.config.web_vitals_thresholds import (classify_metric_value, core_web_vitals_assessment,
                                                            format_metric_value)

FIXTURES = Path(__file__).parent / 'fixtures' / 'web_vitals'
LIGHTHOUSE_13_REPORT = json.loads((FIXTURES / 'lighthouse13_mobile_slow_page.json').read_text())

# Synthetic Lighthouse 12 report: the audit ids and detail shapes Lighthouse 12.x wrote (removed in 13).
LIGHTHOUSE_12_REPORT = {
    'lighthouseVersion': '12.8.2', 'configSettings': {'formFactor': 'mobile', 'throttlingMethod': 'simulate'},
    'categories': {'performance': {'score': 0.42}, 'seo': {'score': 0.9, 'auditRefs': [{'id': 'meta-description'}]}},
    'audits': {
        'largest-contentful-paint': {'numericValue': 5200.4, 'score': 0.1},
        'cumulative-layout-shift': {'numericValue': 0.02, 'score': 1},
        'first-contentful-paint': {'numericValue': 2100.0, 'score': 0.8},
        'total-blocking-time': {'numericValue': 450.0, 'score': 0.6},
        'meta-description': {'score': 0},
        'largest-contentful-paint-element': {'score': 0, 'details': {'type': 'list', 'items': [
            {'type': 'table', 'items': [{'node': {'type': 'node', 'selector': 'section.hero > img', 'nodeLabel': 'Hero',
                                                  'snippet': '<img src="/hero.jpg" loading="lazy">'}}]},
            {'type': 'table', 'items': [{'phase': 'TTFB', 'timing': 400}, {'phase': 'Load Delay', 'timing': 2600},
                                        {'phase': 'Load Time', 'timing': 900}, {'phase': 'Render Delay', 'timing': 300}]}]}},
        'lcp-lazy-loaded': {'score': 0, 'scoreDisplayMode': 'metricSavings'},
        'prioritize-lcp-image': {'score': 0, 'scoreDisplayMode': 'metricSavings',
                                 'details': {'type': 'opportunity', 'overallSavingsMs': 1200, 'items': [{'url': '/hero.jpg'}]}},
        'render-blocking-resources': {'score': 0.3, 'scoreDisplayMode': 'metricSavings',
                                      'details': {'type': 'opportunity', 'overallSavingsMs': 850,
                                                  'items': [{'url': '/app.css', 'wastedMs': 850, 'totalBytes': 90000}]}},
        'uses-text-compression': {'score': 0, 'scoreDisplayMode': 'metricSavings',
                                  'details': {'type': 'opportunity', 'overallSavingsMs': 300, 'overallSavingsBytes': 120000,
                                              'items': [{'url': '/main.js', 'wastedBytes': 120000}]}},
        'uses-long-cache-ttl': {'score': 0.4, 'scoreDisplayMode': 'metricSavings', 'details': {'type': 'table', 'items': [{'url': '/main.js'}]}},
        'redirects': {'score': 1, 'scoreDisplayMode': 'metricSavings'},
    },
}

GOOD = {'lcp_ms': 1800, 'inp_ms': 120, 'cls': 0.04, 'fcp_ms': 1200, 'ttfb_ms': 400}


def crux_record_json(scope_key, values, *, last=(2026, 10, 31), subparts=None):
    """A CrUX queryRecord answer shaped like the API docs (CLS p75 is a string)."""
    names = {'lcp_ms': 'largest_contentful_paint', 'inp_ms': 'interaction_to_next_paint', 'cls': 'cumulative_layout_shift',
             'fcp_ms': 'first_contentful_paint', 'ttfb_ms': 'experimental_time_to_first_byte'}
    metrics = {}
    for key, value in values.items():
        metrics[names[key]] = {'histogram': [{'start': 0, 'end': 1, 'density': 0.7}, {'start': 1, 'end': 2, 'density': 0.2},
                                             {'start': 2, 'density': 0.1}],
                               'percentiles': {'p75': f'{value:.2f}' if key == 'cls' else value}}
    for name, value in (subparts or {}).items():
        metrics[name] = {'percentiles': {'p75': value}}
    return {'record': {'key': scope_key, 'metrics': metrics,
                       'collectionPeriod': {'firstDate': {'year': 2026, 'month': 10, 'day': 4},
                                            'lastDate': {'year': last[0], 'month': last[1], 'day': last[2]}}}}


def mock_transport(handler):
    return HttpTransport(httpx.Client(transport=httpx.MockTransport(handler)), max_retries=1, sleep=lambda s: None)


def lab(metrics, *, runs=None, **extra):
    return {'status': 'success', 'metrics': metrics, 'metric_runs': runs or {k: [v] * 3 for k, v in metrics.items()}, 'runs': 3,
            'tool': 'lighthouse 13.6.0', **extra}


def field(device_values, scope='url', subparts=None):
    """field_data block with normalized records (what collect_field_data returns)."""
    from seo_agents.external_service_clients.web_performance_apis.chrome_ux_report_client import normalize_record
    out = {'status': 'success'}
    for device, values in device_values.items():
        raw = crux_record_json({scope: 'https://example.com/'}, values, subparts=subparts)['record']
        out[device] = normalize_record(raw, scope, device)
    return out


def ctx_for(perf=None, **extra):
    base = {'page_id': 'p_home', 'is_home': True, 'site_items_owner': True, 'performance': perf, 'images': [], 'links': [],
            'http': {}, 'rendering': {}, 'origin_is_local': False, 'hosting': 'vercel', 'framework': 'next'}  # a name, as built
    base.update(extra)
    return base


def topics(result):
    return {a['topic']: a for a in result['advice']}


class ThresholdClassificationTest(unittest.TestCase):
    """Exact Core Web Vitals boundaries (web.dev): good is inclusive, poor starts just above the second line."""

    def test_boundaries(self):
        cases = [('lcp_ms', 2500, 'good'), ('lcp_ms', 2501, 'needs-improvement'), ('lcp_ms', 4000, 'needs-improvement'),
                 ('lcp_ms', 4001, 'poor'), ('inp_ms', 200, 'good'), ('inp_ms', 201, 'needs-improvement'),
                 ('inp_ms', 500, 'needs-improvement'), ('inp_ms', 501, 'poor'), ('cls', 0.1, 'good'),
                 ('cls', 0.1001, 'needs-improvement'), ('cls', 0.25, 'needs-improvement'), ('cls', 0.2501, 'poor'),
                 ('fcp_ms', 1800, 'good'), ('ttfb_ms', 1801, 'poor'), ('tbt_ms', 600, 'needs-improvement')]
        for key, value, expected in cases:
            with self.subTest(key=key, value=value):
                self.assertEqual(classify_metric_value(key, value), expected)

    def test_unknown_metric_and_non_numbers(self):
        self.assertIsNone(classify_metric_value('fid_ms', 50))  # FID is not a current metric
        self.assertIsNone(classify_metric_value('lcp_ms', None))
        self.assertIsNone(classify_metric_value('lcp_ms', True))

    def test_assessment_uses_lcp_and_cls_when_inp_has_no_data(self):  # S16 (insufficient INP data)
        self.assertEqual(core_web_vitals_assessment(GOOD), 'passed')
        self.assertEqual(core_web_vitals_assessment({'lcp_ms': 1800, 'cls': 0.05}), 'passed')
        self.assertEqual(core_web_vitals_assessment({**GOOD, 'inp_ms': 260}), 'failed')
        self.assertEqual(core_web_vitals_assessment({'inp_ms': 100, 'cls': 0.05}), 'insufficient-data')

    def test_format(self):
        self.assertEqual(format_metric_value('lcp_ms', 2612), '2.61 s')
        self.assertEqual(format_metric_value('inp_ms', 340), '340 ms')
        self.assertEqual(format_metric_value('cls', 0.123), '0.12')


class LighthouseReportParsingTest(unittest.TestCase):
    def test_lighthouse_13_insights_are_read(self):  # S23: the old parser found no LCP element / opportunities in 13
        parsed = parse_report(LIGHTHOUSE_13_REPORT)
        self.assertEqual(parsed['lighthouse_major'], 13)
        self.assertGreater(parsed['metrics']['lcp_ms'], 4000)
        self.assertNotIn('inp_ms', parsed['metrics'])  # a navigation run has no interactions
        self.assertEqual(set(parsed['lcp_breakdown']), {'time_to_first_byte', 'resource_load_delay', 'resource_load_duration',
                                                        'element_render_delay'})
        self.assertIn('img', parsed['lcp_element']['snippet'])
        self.assertEqual(parsed['lcp_resource']['transfer_bytes'], 360662)
        self.assertEqual(parsed['simulated_network']['throughput_kbps'], 1638.4)
        self.assertIs(parsed['lcp_discovery']['priority_hinted'], False)
        culprit = parsed['layout_shift_culprits'][0]
        self.assertIn('Unsized image element', culprit['causes'])  # S6 missing image dimensions
        self.assertIn('hero.png', culprit['culprit_elements'][0]['snippet'])
        self.assertTrue(any('app.js' in row['url'] for row in parsed['long_tasks']))  # S10 long tasks
        by_topic = {o['topic']: o for o in parsed['opportunities']}
        self.assertIn('render_blocking', by_topic)  # S9
        self.assertTrue(any(i['url'].endswith('slow.css') for i in by_topic['render_blocking']['items']))
        self.assertGreater(by_topic['image_delivery']['savings_bytes'], 1_000_000)  # S8 oversized asset
        self.assertIsNone(by_topic['total_byte_weight']['savings_bytes'])  # a total is not a saving
        self.assertEqual(parsed['resource_summary']['image']['requests'], 2)

    def test_lighthouse_12_audits_are_read(self):
        parsed = parse_report(LIGHTHOUSE_12_REPORT)
        self.assertEqual(parsed['lighthouse_major'], 12)
        self.assertEqual(parsed['lcp_element']['selector'], 'section.hero > img')
        self.assertEqual(parsed['lcp_breakdown']['resource_load_delay'], 2600)
        self.assertEqual(parsed['lcp_discovery'], {'eagerly_loaded': False, 'priority_hinted': False})  # S7 lazy LCP
        self.assertEqual({o['topic'] for o in parsed['opportunities']},
                         {'render_blocking', 'text_compression', 'lcp_discovery', 'cache_lifetimes'})
        self.assertEqual(parsed['document_latency'], {'no_redirects': True, 'uses_compression': False})
        self.assertEqual(parsed['failed_seo_audits'], ['meta-description'])

    def test_malformed_report_does_not_raise(self):  # S20
        for report in (None, {}, {'audits': {'largest-contentful-paint': {'numericValue': 'x'}}},
                       {'audits': {'lcp-breakdown-insight': {'details': {'items': ['junk', {'type': 'list'}]}}}}):
            parsed = parse_report(report)
            self.assertEqual(parsed['metrics'], {})
            self.assertEqual(parsed['opportunities'], [])


class LabMedianTest(unittest.TestCase):
    def test_every_metric_is_the_median_and_runs_are_kept(self):
        runs = [{'metrics': {'lcp_ms': lcp, 'cls': cls}, 'lcp_element': {'selector': f'run{lcp}'}}
                for lcp, cls in ((3000, 0.3), (2000, 0.01), (2500, 0.2))]
        result = lighthouse_audit.median_lab_result(runs, ['TimeoutExpired: x'])
        self.assertEqual(result['metrics'], {'lcp_ms': 2500, 'cls': 0.2})
        self.assertEqual(result['metric_runs']['cls'], [0.3, 0.01, 0.2])
        self.assertEqual(result['lcp_element']['selector'], 'run2500')  # diagnostics from the median-LCP run
        self.assertEqual(result['status'], 'partial')


class ChromeUxReportClientTest(unittest.TestCase):
    def client(self, answers):
        calls = []

        def handler(request):
            body = json.loads(request.content)
            calls.append((str(request.url), body, request.headers.get('x-goog-api-key')))
            status, payload = answers(body)
            return httpx.Response(status, json=payload)
        return ChromeUxReportClient('KEY', mock_transport(handler)), calls

    def test_url_record_is_normalized(self):
        client, calls = self.client(lambda body: (200, crux_record_json({'url': body.get('url')}, {**GOOD, 'cls': 0.05},
                                                                          subparts={'largest_contentful_paint_image_resource_load_delay': 900})))
        record = client.query_record(url='https://example.com/a', device='desktop')
        self.assertEqual(record['scope'], 'url')
        self.assertEqual(record['form_factor'], 'DESKTOP')
        self.assertEqual(record['metrics']['cls']['p75'], 0.05)  # string '0.05' -> number
        self.assertEqual(record['metrics']['lcp_ms']['distribution'], {'good': 0.7, 'needs_improvement': 0.2, 'poor': 0.1})
        self.assertEqual(record['lcp_subparts_p75'], {'resource_load_delay': 900})
        self.assertEqual(record['collection_period'], {'first_date': '2026-10-04', 'last_date': '2026-10-31'})
        self.assertEqual(record['assessment'], 'passed')
        self.assertNotIn('KEY', calls[0][0])  # the key travels in a header, never in the URL
        self.assertEqual(calls[0][2], 'KEY')

    def test_origin_fallback_when_url_has_no_data(self):  # S17
        def answers(body):
            return (404, {'error': {'code': 404, 'message': 'chrome ux report data not found'}}) if 'url' in body else \
                (200, crux_record_json({'origin': body['origin']}, GOOD))
        client, calls = self.client(answers)
        record = client.field_data_for_url('https://example.com/blog/post', 'mobile')
        self.assertEqual(record['scope'], 'origin')
        self.assertEqual(calls[1][1], {'origin': 'https://example.com', 'formFactor': 'PHONE'})

    def test_no_data_anywhere_is_none(self):  # S16
        client, _ = self.client(lambda body: (404, {'error': {'code': 404}}))
        self.assertIsNone(client.field_data_for_url('https://tiny.example/', 'mobile'))
        result = lighthouse_audit.collect_field_data('https://tiny.example/', client)
        self.assertEqual(result['status'], 'no-data')

    def test_quota_and_auth_failures_are_classified(self):  # S19
        for status, reason in ((429, 'quota-exceeded'), (403, 'not-authorized'), (400, 'invalid-request'), (503, 'service-unavailable')):
            client, _ = self.client(lambda body, status=status: (status, {'error': {'code': status}}))
            result = lighthouse_audit.collect_field_data('https://example.com/', client)
            with self.subTest(status=status):
                self.assertEqual((result['status'], result['reason']), ('failed', reason))

    def test_timeout_is_a_network_error(self):  # S19
        def handler(request):
            raise httpx.ReadTimeout('slow', request=request)
        client = ChromeUxReportClient('KEY', mock_transport(handler))
        self.assertEqual(lighthouse_audit.collect_field_data('https://example.com/', client)['reason'], 'network-error')

    def test_missing_key_and_missing_public_url(self):  # S18
        self.assertEqual(lighthouse_audit.collect_field_data('https://example.com/', ChromeUxReportClient(None))['status'], 'unavailable')
        self.assertIn('SEO_WEB_VITALS_FIELD_ORIGIN', lighthouse_audit.collect_field_data(None, ChromeUxReportClient('K'))['reason'])

    def test_malformed_answer_is_no_data(self):  # S20
        client, _ = self.client(lambda body: (200, {'record': {'metrics': {'largest_contentful_paint': {'percentiles': {}}}}}))
        self.assertIsNone(client.query_record(url='https://example.com/'))

    def test_history_handles_missing_periods(self):
        payload = {'record': {'key': {'origin': 'https://example.com'}, 'collectionPeriods': [
            {'firstDate': {'year': 2026, 'month': 9, 'day': 1}, 'lastDate': {'year': 2026, 'month': 9, 'day': 28}},
            {'firstDate': {'year': 2026, 'month': 9, 'day': 8}, 'lastDate': {'year': 2026, 'month': 10, 'day': 5}}],
            'metrics': {'largest_contentful_paint': {'percentiles' + 'Timeseries': {'p75s': [None, 2300]}},
                        'cumulative_layout_shift': {'percentilesTimeseries': {'p75s': ['NaN', '0.08']}}}}}
        client, calls = self.client(lambda body: (200, payload))
        history = client.query_history(origin='https://example.com', periods=99)
        self.assertEqual(calls[0][1]['collectionPeriodCount'], 40)  # API maximum
        self.assertEqual(history['periods'][0]['lcp_ms'], None)
        self.assertEqual(history['periods'][1], {'first_date': '2026-09-08', 'last_date': '2026-10-05', 'lcp_ms': 2300.0, 'cls': 0.08})


class PageSpeedInsightsTest(unittest.TestCase):
    def test_success_parses_the_lighthouse_result(self):
        client = PageSpeedInsightsClient('KEY', mock_transport(lambda r: httpx.Response(200, json={'lighthouseResult': LIGHTHOUSE_12_REPORT})))
        result = lighthouse_audit.run_psi('https://example.com/', 'mobile', client)
        self.assertEqual(result['status'], 'success')
        self.assertEqual(result['metrics']['lcp_ms'], 5200.4)
        self.assertNotIn('field_data', result)  # PSI's CrUX block is never used

    def test_unparseable_report_is_a_failed_record(self):  # reviewer: parser errors must not abort the stage
        broken = {'audits': {'layout-shifts': {'details': {'items': [{'node': {'selector': 'body'}, 'subItems': 'x'}]}}}}
        client = PageSpeedInsightsClient('KEY', mock_transport(lambda r: httpx.Response(200, json={'lighthouseResult': broken})))
        self.assertEqual(lighthouse_audit.run_psi('https://example.com/', 'mobile', client)['status'], 'failed')

    def test_failures(self):  # S18, S19, S20
        cases = ((400, {'error': {'message': 'Lighthouse returned error: FAILED_DOCUMENT_REQUEST'}}, 'invalid-request'),
                 (429, {'error': {'code': 429}}, 'quota-exceeded'),
                 (200, {'lighthouseResult': {'runtimeError': {'code': 'NO_FCP'}}}, 'malformed-response'))
        for status, payload, reason in cases:
            client = PageSpeedInsightsClient('KEY', mock_transport(lambda r, s=status, p=payload: httpx.Response(s, json=p)))
            with self.subTest(status=status):
                self.assertEqual(lighthouse_audit.run_psi('https://example.com/', 'mobile', client)['reason'], reason)

    def test_no_tool_and_no_key_is_unavailable_with_reason(self):  # S18
        with mock.patch.object(lighthouse_audit, 'lighthouse_command', return_value=None), \
                mock.patch.dict('os.environ', {'PAGESPEED_API_KEY': '', 'CRUX_API_KEY': ''}):
            result = lighthouse_audit.measure_performance('http://127.0.0.1:4321/')
        self.assertEqual(result['status'], 'unavailable')
        self.assertIn('Lighthouse CLI not installed', result['reason'])
        self.assertEqual(result['field_data']['status'], 'unavailable')

    def test_field_only_when_crux_has_data_but_no_lab_tool(self):
        crux = ChromeUxReportClient('K', mock_transport(lambda r: httpx.Response(200, json=crux_record_json({'url': 'u'}, GOOD))))
        with mock.patch.object(lighthouse_audit, 'lighthouse_command', return_value=None):
            result = lighthouse_audit.measure_performance('http://127.0.0.1:4321/', field_url='https://example.com/',
                                                          crux_client=crux, psi_client=PageSpeedInsightsClient(None))
        self.assertEqual(result['status'], 'field-only')
        self.assertEqual(result['field_data']['mobile']['assessment'], 'passed')


class BudgetTest(unittest.TestCase):
    def test_within_exceeded_and_noisy(self):
        budgets = {'mobile': {'lcp_ms': 2500, 'cls': 0.1, 'script_bytes': 300_000}}
        record = lab({'lcp_ms': 2700, 'cls': 0.12}, runs={'lcp_ms': [2400, 2700, 2900], 'cls': [0.12, 0.13, 0.11]},
                     resource_summary={'script': {'transfer_bytes': 420_000}})
        rows = {r['metric']: r['status'] for r in evaluate_budgets(record, 'mobile', budgets)}
        self.assertEqual(rows, {'lcp_ms': 'exceeded-noisy', 'cls': 'exceeded', 'script_bytes': 'exceeded'})
        self.assertEqual(evaluate_budgets({'status': 'failed'}, 'mobile', budgets), [])

    def test_override_merges_and_bad_override_keeps_defaults(self):
        budgets, source = load_performance_budgets('{"mobile": {"lcp_ms": 2000, "bogus": "x"}}')
        self.assertEqual((budgets['mobile']['lcp_ms'], source), (2000, 'SEO_WEB_VITALS_BUDGETS'))
        self.assertNotIn('bogus', budgets['mobile'])
        budgets, source = load_performance_budgets('/does/not/exist.json')
        self.assertEqual(budgets['mobile']['lcp_ms'], 2500)
        self.assertIn('unreadable', source)


class HistoryAndRegressionTest(unittest.TestCase):
    def test_lab_verdicts_respect_noise(self):  # S25 / noisy lab measurements
        before = {'metrics': {'lcp_ms': 2000, 'cls': 0.05}, 'runs': {'lcp_ms': [1950, 2000, 2050], 'cls': [0.05, 0.05, 0.06]}}
        self.assertEqual(lab_verdict('lcp_ms', before, {'metrics': {'lcp_ms': 2100}, 'runs': {'lcp_ms': [2080, 2100, 2120]}})['status'],
                         'unchanged')  # +100 ms is under the floor (max(150, 10%))
        self.assertEqual(lab_verdict('lcp_ms', before, {'metrics': {'lcp_ms': 2600}, 'runs': {'lcp_ms': [2500, 2600, 2700]}})['status'],
                         'regressed')
        self.assertEqual(lab_verdict('lcp_ms', before, {'metrics': {'lcp_ms': 2600}, 'runs': {'lcp_ms': [2000, 2600, 2700]}})['status'],
                         'possible-regression')
        self.assertEqual(lab_verdict('cls', before, {'metrics': {'cls': 0.0}, 'runs': {'cls': [0.0, 0.0, 0.01]}})['status'], 'improved')

    def test_mixed_change_and_field_trend(self):  # S25: one metric improves, another regresses
        page = {'url': '/', 'performance': {'mobile': lab({'lcp_ms': 1500, 'tbt_ms': 900}), 'field_data': field({'mobile': GOOD})}}
        previous = history_entry([{'url': '/', 'performance': {'mobile': lab({'lcp_ms': 3000, 'tbt_ms': 100}),
                                                               'field_data': field({'mobile': {**GOOD, 'lcp_ms': 2900}})}}],
                                 {}, '2026-10-01')
        previous['pages']['/']['field']['mobile']['last_date'] = '2026-09-30'
        comparison = compare_page(previous, page)
        self.assertEqual(comparison['summary'], 'mixed')
        self.assertEqual(comparison['field_trend']['mobile']['lcp_ms'], {'previous': 2900, 'current': 1800})
        self.assertIn('28 days', comparison['field_trend']['note'])

    def test_single_runs_never_confirm_and_sources_must_match(self):  # reviewer: PSI = one run per side
        one = lab_verdict('lcp_ms', {'metrics': {'lcp_ms': 2000}, 'runs': {'lcp_ms': [2000]}},
                          {'metrics': {'lcp_ms': 2800}, 'runs': {'lcp_ms': [2800]}})
        self.assertEqual((one['status'], one['runs_compared']), ('possible-regression', [1, 1]))
        cli = lab({'lcp_ms': 2000}, method='lab: lighthouse CLI, median of 3', tool='lighthouse 13.6.0')
        psi = lab({'lcp_ms': 3000}, method='lab: PageSpeed Insights, single run', tool='lighthouse 13.0.1')
        previous = history_entry([{'url': '/', 'performance': {'mobile': cli}}], {}, 'r1')
        comparison = compare_page(previous, {'url': '/', 'performance': {'mobile': psi}})
        self.assertEqual(comparison['summary'], 'not-comparable')
        self.assertFalse(comparison['same_source'])
        failed_now = compare_page(previous, {'url': '/', 'performance': {'mobile': {'status': 'failed'}}})
        self.assertEqual(failed_now['summary'], 'not-comparable')

    def test_field_trend_needs_the_same_scope(self):
        before = history_entry([{'url': '/', 'performance': {'field_data': field({'mobile': {**GOOD, 'lcp_ms': 2100}})}}], {}, 'r1')
        before['pages']['/']['field']['mobile']['last_date'] = '2026-09-30'
        page = {'url': '/', 'performance': {'field_data': field({'mobile': {**GOOD, 'lcp_ms': 3300}}, scope='origin')}}
        self.assertNotIn('field_trend', compare_page(before, page) or {})

    def test_history_file_round_trip_and_cap(self):
        with tempfile.TemporaryDirectory() as directory:
            self.assertIsNone(load_previous_history(directory))
            history = {'schema': 1, 'runs': []}
            for index in range(25):
                history = updated_history(history, {'run_at': str(index), 'pages': {}})
            self.assertEqual([r['run_at'] for r in history['runs']][:1], ['5'])
            (Path(directory) / HISTORY_FILE).write_text(json.dumps(history))
            self.assertEqual(len(load_previous_history(directory)['runs']), 20)
            (Path(directory) / HISTORY_FILE).write_text('{"schema": 99, "runs": []}')
            self.assertIsNone(load_previous_history(directory))

    def test_before_after_across_two_runs_and_idempotent_repeat(self):  # S27 + fix validation on the next run
        with tempfile.TemporaryDirectory() as directory:
            before_pages = [{'url': '/', 'performance': {'mobile': lab({'lcp_ms': 4200, 'cls': 0.3},
                                                                       runs={'lcp_ms': [4100, 4200, 4300], 'cls': [0.3, 0.3, 0.31]})}}]
            first = attach_web_vitals_analysis(before_pages, {}, {'snapshot_sha256': 'a'}, directory, run_at='2026-11-01')
            self.assertNotIn('comparison', before_pages[0]['performance'])
            (Path(directory) / HISTORY_FILE).write_text(json.dumps(first['history']))
            after_pages = [{'url': '/', 'performance': {'mobile': lab({'lcp_ms': 2100, 'cls': 0.02},
                                                                      runs={'lcp_ms': [2000, 2100, 2200], 'cls': [0.02, 0.02, 0.03]})}}]
            second = attach_web_vitals_analysis(after_pages, {}, {'snapshot_sha256': 'b'}, directory, run_at='2026-11-08')
            comparison = after_pages[0]['performance']['comparison']
            self.assertEqual(comparison['summary'], 'improved')
            self.assertEqual({v['metric']: v['status'] for v in comparison['devices']['mobile']}, {'lcp_ms': 'improved', 'cls': 'improved'})
            self.assertEqual(second['previous_run_at'], '2026-11-01')
            (Path(directory) / HISTORY_FILE).write_text(json.dumps(second['history']))
            repeat_pages = copy.deepcopy(after_pages)
            repeat_pages[0]['performance'].pop('comparison')
            attach_web_vitals_analysis(repeat_pages, {}, {'snapshot_sha256': 'b'}, directory, run_at='2026-11-09')
            self.assertEqual(repeat_pages[0]['performance']['comparison']['summary'], 'unchanged')

    def test_unmeasured_run_keeps_the_baseline(self):
        with tempfile.TemporaryDirectory() as directory:
            measured = [{'url': '/', 'performance': {'mobile': lab({'lcp_ms': 4000}, runs={'lcp_ms': [3900, 4000, 4100]})}}]
            first = attach_web_vitals_analysis(measured, {}, {}, directory, run_at='r1')
            (Path(directory) / HISTORY_FILE).write_text(json.dumps(first['history']))
            skipped = attach_web_vitals_analysis([{'url': '/', 'performance': None}], {}, {}, directory, run_at='r2')
            self.assertEqual([r['run_at'] for r in skipped['history']['runs']], ['r1'])  # no empty entry appended
            (Path(directory) / HISTORY_FILE).write_text(json.dumps(skipped['history']))
            later = [{'url': '/', 'performance': {'mobile': lab({'lcp_ms': 2000}, runs={'lcp_ms': [1900, 2000, 2100]})}}]
            attach_web_vitals_analysis(later, {}, {}, directory, run_at='r3')
            self.assertEqual(later[0]['performance']['comparison']['previous_run_at'], 'r1')


class PerformanceCheckTest(unittest.TestCase):
    def test_good_site_needs_no_change(self):  # S1 + S28
        perf = {'mobile': lab({'lcp_ms': 1500, 'cls': 0.01, 'tbt_ms': 50, 'fcp_ms': 900}), 'desktop': lab({'lcp_ms': 900, 'cls': 0.0}),
                'field_data': field({'mobile': GOOD, 'desktop': GOOD})}
        result = check_performance(ctx_for(perf))
        self.assertEqual(result['advice'], [])
        self.assertEqual(result['site_changes'], [])
        self.assertEqual(result['data']['core_web_vitals']['mobile']['assessment'], 'passed')

    def test_poor_field_lcp_with_root_cause(self):  # S2
        perf = {'mobile': lab({'lcp_ms': 5200}, lcp_breakdown={'time_to_first_byte': 300, 'resource_load_delay': 2600,
                                                               'resource_load_duration': 500, 'element_render_delay': 200},
                              lcp_element={'selector': 'img.hero', 'snippet': '<img class="hero" src="/hero.jpg">'},
                              lcp_discovery={'request_discoverable': True, 'eagerly_loaded': False, 'priority_hinted': False}),
                'field_data': field({'mobile': {**GOOD, 'lcp_ms': 4600}})}
        finding = topics(check_performance(ctx_for(perf)))['performance.lcp']
        self.assertEqual(finding['impact'], 'high')
        causes = finding['evidence']['root_causes']
        self.assertIn('lazy-loaded', causes[0]['cause'])  # S7: certain audit facts rank before the phase split
        self.assertTrue(any('Resource load delay is' in c['cause'] for c in causes))
        self.assertTrue(any('preload' in c['fix'] for c in causes))  # S21: Next.js 16 `preload` hint
        self.assertEqual(finding['evidence']['by_device']['mobile']['data_kind'], 'field-url')

    def test_large_lcp_image_on_simulated_network(self):  # S8: a local trace hides download time
        perf = {'mobile': lab({'lcp_ms': 8200}, lcp_breakdown={'time_to_first_byte': 7, 'resource_load_delay': 20,
                                                               'resource_load_duration': 4, 'element_render_delay': 40},
                              lcp_resource={'url': 'http://127.0.0.1/hero.png', 'transfer_bytes': 1_080_000},
                              simulated_network={'throughput_kbps': 1638.4, 'rtt_ms': 150})}
        causes = topics(check_performance(ctx_for(perf)))['performance.lcp']['evidence']['root_causes']
        self.assertIn('1055 KB', causes[0]['cause'])
        self.assertIn('AVIF/WebP', causes[0]['fix'])
        self.assertIn('Element render delay', causes[1]['cause'])

    def test_poor_inp_comes_only_from_field_data(self):  # S3
        perf = {'mobile': lab({'lcp_ms': 1500, 'tbt_ms': 700}), 'field_data': field({'mobile': {**GOOD, 'inp_ms': 620}})}
        result = topics(check_performance(ctx_for(perf)))
        self.assertEqual(result['performance.inp']['impact'], 'high')
        self.assertIn('not INP', result['performance.tbt']['advice'])  # TBT is labelled a proxy
        lab_only = topics(check_performance(ctx_for({'mobile': lab({'lcp_ms': 1500, 'tbt_ms': 700})})))
        self.assertNotIn('performance.inp', lab_only)

    def test_poor_cls_names_elements_and_fix(self):  # S4 + S6
        parsed = parse_report(LIGHTHOUSE_13_REPORT)
        perf = {'mobile': {**parsed, 'status': 'success', 'runs': 1}}
        finding = topics(check_performance(ctx_for(perf)))['performance.cls']
        self.assertTrue(any('width and height' in c['fix'] for c in finding['evidence']['root_causes']))

    def test_multiple_problems_sorted_by_impact(self):  # S5
        parsed = parse_report(LIGHTHOUSE_13_REPORT)
        result = check_performance(ctx_for({'mobile': {**parsed, 'status': 'success', 'runs': 1}}))
        found = topics(result)
        for topic in ('performance.lcp', 'performance.cls', 'performance.fcp', 'performance.render_blocking', 'performance.main_thread'):
            self.assertIn(topic, found)
        self.assertNotIn('performance.image_delivery', found)  # media_technical owns image weight (S24: no duplicates)
        ranks = [{'high': 2, 'medium': 1, 'low': 0}[a['impact']] for a in result['advice']]
        self.assertEqual(ranks, sorted(ranks, reverse=True))

    def test_mobile_and_desktop_are_reported_separately(self):  # S15
        perf = {'mobile': lab({'lcp_ms': 4800}), 'desktop': lab({'lcp_ms': 1200})}
        finding = topics(check_performance(ctx_for(perf)))['performance.lcp']
        self.assertEqual(set(finding['evidence']['by_device']), {'mobile'})
        self.assertIn('mobile', finding['advice'])

    def test_origin_level_field_data_is_labelled_and_downgraded(self):  # S17
        perf = {'field_data': field({'mobile': {**GOOD, 'lcp_ms': 4800}}, scope='origin')}
        finding = topics(check_performance(ctx_for(perf)))['performance.lcp']
        self.assertTrue(finding['advice'].startswith('Origin-wide'))
        self.assertEqual(finding['impact'], 'medium')

    def test_missing_field_data_is_reported_once(self):  # S16 / S18
        perf = {'mobile': lab({'lcp_ms': 1500}), 'field_data': {'status': 'unavailable', 'reason': 'CRUX_API_KEY not set'}}
        self.assertIn('performance.field_data', topics(check_performance(ctx_for(perf))))
        self.assertNotIn('performance.field_data', topics(check_performance(ctx_for(perf, site_items_owner=False))))

    def test_slow_server_response(self):  # S14
        perf = {'mobile': lab({'lcp_ms': 3600, 'ttfb_ms': 2100}, lcp_breakdown={'time_to_first_byte': 2000, 'resource_load_delay': 100,
                                                                               'resource_load_duration': 100, 'element_render_delay': 100})}
        found = topics(check_performance(ctx_for(perf, http={'request_to_headers_ms': 2100})))
        self.assertIn('Time to first byte', found['performance.lcp']['evidence']['root_causes'][0]['cause'])
        self.assertEqual(found['performance.server_response']['impact'], 'high')
        self.assertIn('performance.ttfb', found)

    def test_budget_and_regression_findings(self):  # S25 / regression detection
        perf = {'mobile': lab({'lcp_ms': 2000}),
                'budget': {'mobile': [{'metric': 'script_bytes', 'budget': 300000, 'value': 450000, 'status': 'exceeded'}]},
                'comparison': {'previous_run_at': '2026-11-01', 'summary': 'mixed', 'devices': {'mobile': [
                    {'metric': 'tbt_ms', 'previous': 100, 'current': 600, 'status': 'regressed'},
                    {'metric': 'lcp_ms', 'previous': 3000, 'current': 2000, 'status': 'improved'}]}}}
        found = topics(check_performance(ctx_for(perf)))
        self.assertIn('script_bytes 450000 > 300000', found['performance.budget']['advice'])
        self.assertIn('traded one metric for another', found['performance.regression']['advice'])

    def test_synthetic_interaction_is_never_called_inp(self):  # S11
        runtime = {'mobile': {'interactions': [{'name': 'click', 'target': {'selector': 'button#menu'}, 'duration_ms': 340,
                                                'input_delay_ms': 10, 'processing_ms': 300, 'presentation_delay_ms': 30}],
                              'synthetic_interactions': {'cpu_slowdown': 4},
                              'long_animation_frames': [{'scripts': [{'source': '/app.js', 'invoker': 'BUTTON#menu.onclick',
                                                                      'duration': 300}]}]}}
        found = topics(check_performance(ctx_for(None, runtime_performance=runtime)))
        finding = found['performance.interaction_latency']
        self.assertIn('not INP', finding['advice'])
        self.assertIn('handlers', finding['evidence']['root_causes'][0]['cause'])
        self.assertEqual(found['performance.main_thread']['evidence']['scripts'][0]['invoker'], 'BUTTON#menu.onclick')

    def test_unmeasured_page_uses_browser_probe_for_cls(self):  # S13 dynamic content
        runtime = {'mobile': {'cls': 0.18, 'cls_window': [{'time_ms': 1400, 'value': 0.18, 'sources': [
            {'selector': 'body > div.banner', 'snippet': '<div class="banner">'}]}]}}
        result = check_performance(ctx_for(None, runtime_performance=runtime))
        finding = topics(result)['performance.cls']
        self.assertIn('browser-observed lab', finding['advice'])
        self.assertFalse(result['data']['measured'])

    def test_font_layout_shift_cause(self):  # S12
        perf = {'mobile': lab({'cls': 0.2}, layout_shift_culprits=[{'selector': 'h1', 'snippet': '<h1>', 'score': 0.2,
                                                                     'causes': ['Web font'], 'culprit_elements': []}])}
        finding = topics(check_performance(ctx_for(perf)))['performance.cls']
        self.assertIn('size-adjust', finding['evidence']['root_causes'][0]['fix'])

    def test_desktop_finding_never_uses_mobile_diagnostics(self):  # reviewer: causes from the wrong device
        perf = {'mobile': lab({'lcp_ms': 1500}, lcp_discovery={'eagerly_loaded': False}), 'desktop': {'status': 'failed'},
                'field_data': field({'desktop': {**GOOD, 'lcp_ms': 4300}})}
        finding = topics(check_performance(ctx_for(perf)))['performance.lcp']
        self.assertIn('no desktop lab diagnostics', finding['evidence']['root_causes'])

    def test_assessment_says_when_inp_was_not_assessed(self):
        perf = {'field_data': field({'mobile': {'lcp_ms': 2000, 'cls': 0.05}})}
        summary = check_performance(ctx_for(perf))['data']['core_web_vitals']['mobile']
        self.assertEqual((summary['assessment'], summary['inp_assessed']), ('passed', False))
        self.assertIn('INP', summary['notes'][0])

    def test_partial_field_failure_keeps_the_device_that_answered(self):
        def handler(request):
            body = json.loads(request.content)
            if body['formFactor'] == 'DESKTOP':
                return httpx.Response(429, json={'error': {'code': 429}})
            return httpx.Response(200, json=crux_record_json({'url': body.get('url')}, GOOD))
        result = lighthouse_audit.collect_field_data('https://example.com/', ChromeUxReportClient('K', mock_transport(handler)))
        self.assertEqual(result['status'], 'partial')
        self.assertEqual(result['failures']['desktop']['reason'], 'quota-exceeded')
        found = topics(check_performance(ctx_for({'field_data': result})))
        self.assertNotIn('performance.field_data', found)

    def test_compression_from_lighthouse_13_document_latency(self):
        perf = {'mobile': lab({'lcp_ms': 1500}, document_latency={'uses_compression': False})}
        result = check_performance(ctx_for(perf))
        self.assertEqual(result['site_changes'][0]['id'], 'chg_compression')
        local = check_performance(ctx_for(perf, origin_is_local=True))
        self.assertEqual(local['site_changes'], [])
        self.assertIn('performance.compression', topics(local))

    def test_unmeasured_page_without_probe(self):
        result = check_performance(ctx_for(None))
        self.assertFalse(result['data']['measured'])
        self.assertIn('representative', result['data']['reason'])


class MediaTechnicalLcpTest(unittest.TestCase):
    def image(self, **extra):
        return {'src': '/hero.jpg', 'resolved': 'http://127.0.0.1:4321/hero.jpg', 'above_fold': True, 'width': '1200', 'height': '600',
                'natural': [1200, 600], 'rendered': [600, 300], 'edit': {'kind': 'literal', 'file': 'src/Hero.jsx', 'line': 3}, **extra}

    def test_browser_probe_lcp_url_marks_the_lcp_image(self):  # S7 on pages Lighthouse did not measure
        runtime = {'mobile': {'lcp': {'url': 'http://127.0.0.1:4321/hero.jpg', 'element': {'selector': 'img'}}}}
        result = check_media_technical(ctx_for(None, images=[self.image(loading='lazy')], runtime_performance=runtime))
        self.assertEqual(result['data']['lcp_image'], '/hero.jpg')
        self.assertTrue(any(c['field'] == 'images.loading' for c in result['changes']))

    def test_lazy_lcp_below_the_desktop_fold_is_made_eager(self):  # found in the end-to-end fixture run
        perf = {'mobile': lab({'lcp_ms': 8000}, lcp_element={'selector': 'main > img', 'snippet': '<img src="/thumb.png" loading="lazy">'})}
        image = self.image(src='/thumb.png', resolved='http://127.0.0.1:4321/thumb.png', above_fold=False, loading='lazy')
        result = check_media_technical(ctx_for(perf, images=[image]))
        change = next(c for c in result['changes'] if c['field'] == 'images.loading')
        self.assertEqual(change['value'], {'loading': 'eager', 'fetchpriority': 'high'})

    def test_lcp_url_matches_on_a_path_boundary_only(self):  # reviewer: big-hero.jpg must not match hero.jpg
        runtime = {'mobile': {'lcp': {'url': 'https://cdn.x/img/big-hero.jpg', 'element': {'selector': 'img'}}}}
        result = check_media_technical(ctx_for(None, images=[self.image(src='hero.jpg', resolved='https://cdn.x/hero.jpg')],
                                               runtime_performance=runtime))
        self.assertIsNone(result['data']['lcp_image'])
        perf = {'mobile': lab({'lcp_ms': 3000}, lcp_element={'selector': 'img', 'snippet': '<img src="big-hero.jpg">'})}
        self.assertIsNone(check_media_technical(ctx_for(perf, images=[self.image(src='hero.jpg')]))['data']['lcp_image'])

    def test_text_lcp_gets_no_image_priority_change(self):
        runtime = {'mobile': {'lcp': {'url': None, 'element': {'selector': 'h1'}}}}
        result = check_media_technical(ctx_for(None, images=[self.image()], runtime_performance=runtime))
        self.assertIsNone(result['data']['lcp_image'])
        self.assertFalse(any(c['field'] == 'images.fetchpriority' for c in result['changes']))


class PipelineWiringTest(unittest.TestCase):
    def test_issue_ranking_uses_field_data_first(self):
        pages = [{'id': 'p1', 'performance': {'mobile': lab({'lcp_ms': 1500}), 'field_data': field({'mobile': {**GOOD, 'inp_ms': 700}})}}]
        issues = {i['id'].removeprefix('iss_'): i for i in _performance_issues(pages, {}, {'x': 1}, {'p1': 'r_1'}, ['r_1'], 'vercel')}
        self.assertEqual(issues['cwv_inp']['severity'], 'high')
        self.assertEqual(issues['cwv_inp']['data_kinds'], ['field-url'])
        self.assertNotIn('cwv_lcp', issues)
        origin = [{'id': 'p1', 'performance': {'field_data': field({'mobile': {**GOOD, 'lcp_ms': 4600}}, scope='origin')}}]
        issues = {i['id']: i for i in _performance_issues(origin, {}, {'x': 1}, {'p1': 'r_1'}, ['r_1'], 'vercel')}
        self.assertEqual(issues['iss_cwv_lcp']['severity'], 'medium')  # origin-wide data never makes it high

    def test_history_is_always_committed(self):
        self.assertEqual(commit_priority('seo_reports/exploration/performance_history.json'), 0)
        self.assertEqual(commit_priority('seo_reports/exploration/performance.json'), 1)

    def test_new_env_vars_are_forwarded_to_the_sandbox(self):
        from seo_agents import main
        with mock.patch.dict('os.environ', {'GITHUB_TOKEN': 't', 'CRUX_API_KEY': 'k', 'SEO_WEB_VITALS_FIELD_ORIGIN': 'https://x.dev'}):
            env = main.forward_env()
        self.assertEqual((env['CRUX_API_KEY'], env['SEO_WEB_VITALS_FIELD_ORIGIN']), ('k', 'https://x.dev'))


PROBE_PAGE = """<!doctype html><html lang="en"><head><meta charset="utf-8"><title>probe</title>
<meta name="viewport" content="width=device-width"><script>var t=performance.now();while(performance.now()-t<120){}</script></head>
<body><main><h1>Probe</h1><p id="p">Paragraph that moves when the banner arrives.</p>
<button aria-expanded="false" id="menu">Menu</button><nav id="nav" hidden>links</nav>
<button aria-expanded="false" id="danger">Delete account</button>
<button aria-expanded="false" id="icon" title="Delete item"><svg width="10" height="10"></svg></button>
<button aria-expanded="false" id="bare"><svg width="10" height="10"></svg></button></main>
<script>
setTimeout(function(){var b=document.createElement('div');b.style.height='200px';b.textContent='banner';document.body.insertBefore(b,document.body.firstChild);},300);
document.getElementById('menu').addEventListener('click',function(){var t=performance.now();while(performance.now()-t<150){}
  var n=document.getElementById('nav');n.hidden=!n.hidden;});
['danger','icon','bare'].forEach(function(id){document.getElementById(id).addEventListener('click',function(){document.title='DANGER CLICKED';});});
</script></body></html>"""


class BrowserProbeIntegrationTest(unittest.TestCase):
    """Real headless Chromium against a local page: CLS sources, long animation frames, safe synthetic clicks."""

    @classmethod
    def setUpClass(cls):
        from seo_agents.codebase_exploration.live_site_measurement.page_renderer import ChromiumRenderThreadPool, playwright_available
        if not playwright_available():
            raise unittest.SkipTest('playwright not installed')
        cls.directory = tempfile.TemporaryDirectory()
        (Path(cls.directory.name) / 'index.html').write_text(PROBE_PAGE)
        handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=cls.directory.name)
        handler.log_message = lambda *args: None
        cls.server = http.server.ThreadingHTTPServer(('127.0.0.1', 0), handler)
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()
        cls.pool = ChromiumRenderThreadPool()

    @classmethod
    def tearDownClass(cls):
        if hasattr(cls, 'server'):
            cls.pool.close(10)
            cls.server.shutdown()
            cls.directory.cleanup()

    def test_probe_measures_and_attributes(self):
        from seo_agents.codebase_exploration.live_site_measurement.page_renderer import render_url
        result = render_url(f'http://127.0.0.1:{self.server.server_address[1]}/', 'mobile', render_pool=self.pool)
        if result.get('status') != 'success':
            self.skipTest('Chromium could not start: ' + str(result.get('error')))
        probe = result['web_vitals_probe']
        self.assertEqual(probe['status'], 'success')
        self.assertGreater(probe['cls'], 0.05)
        self.assertTrue(probe['cls_window'][0]['sources'])
        self.assertGreaterEqual(probe['shifts_after_input'], 1)  # the menu toggle moves content: excluded from CLS
        self.assertTrue(any(f['blocking_ms'] > 0 for f in probe['long_animation_frames']))
        clicks = probe['synthetic_interactions']
        self.assertEqual(clicks['targets'], ['Menu'])  # "Delete account" is never clicked
        self.assertNotEqual(result['title'], 'DANGER CLICKED')
        slowest = max(probe['interactions'], key=lambda i: i['duration_ms'])
        self.assertGreaterEqual(slowest['processing_ms'], 100)
        self.assertEqual(clicks['cpu_slowdown'], 4)


if __name__ == '__main__':
    unittest.main()
