"""The healthy seo_reports/ tree SyntheticReportsBuilder starts from: a small site with nothing wrong in its reports.

healthy_report_files() returns {path under seo_reports/: content}; content is a dict / list (written as JSON), a
CsvReport (written as CSV) or a str (written as is). The shapes are copied from what the real writers produce, so the
tree is something the real pipeline could have written:

    exploration   site_model_writer.write_model, repo_context_writer.build_repo_context, exploration_writer.write_exploration
    keywords      keyword_report_output/keyword_report_writer.py (KeywordReportWriter.write)
    on-page       optimization_report_output/onpage_report_writer.py (write_outputs), change_operations.make_change
    off-page      off_page_report_output/off_page_report_writer.py, outreach_ledger/outreach_ledger.py

The site: https://www.example.com with three pages (home, pricing, one blog guide), analysed from a checkout at
SANDBOX_CHECKOUT (where docker_sandbox/git_repository_cloner.py clones). Page ids are readable here ('p_home');
real ids are content hashes ('p_42099b4af0'). The run happens on 2026-01-01 around 09:00 UTC, the same clock
SyntheticRunBuilder uses, so the two builders describe one run.
"""

import copy
from dataclasses import dataclass, field
import hashlib

SITE_ORIGIN = 'https://www.example.com'
SITE_DOMAIN = 'example.com'
GITHUB_URL = 'https://github.com/example/site'
COMMIT_SHA = 'a' * 40
SANDBOX_CHECKOUT = '/tmp/seo-agents/site'
SANDBOX_REPORTS_DIR = SANDBOX_CHECKOUT + '/seo_reports'
RUN_TIME = '2026-01-01T09:00:20Z'                 # inside the run SyntheticRunBuilder describes
EARLIER_RUN_TIME = '2025-12-20T10:00:00Z'         # a previous run (the ledger is carried from run to run)

HOME_PAGE_ID, PRICING_PAGE_ID, GUIDE_PAGE_ID = 'p_home', 'p_pricing', 'p_guide'
PAGES = (
    {'id': HOME_PAGE_ID, 'url': '/', 'template': 'src/pages/Home.jsx', 'title': 'Acme Planner',
     'h1': 'Plan projects together', 'primary': 'project management software for small teams',
     'secondary': 'simple project planning tool'},
    {'id': PRICING_PAGE_ID, 'url': '/pricing', 'template': 'src/pages/Pricing.jsx', 'title': 'Pricing',
     'h1': 'Pricing', 'primary': 'project management software pricing', 'secondary': 'project planner cost per user'},
    {'id': GUIDE_PAGE_ID, 'url': '/blog/sprint-planning-guide', 'template': 'src/pages/Guide.jsx',
     'title': 'Sprint planning guide', 'h1': 'Sprint planning guide', 'primary': 'how to run a sprint planning meeting',
     'secondary': 'sprint planning agenda template'},
)
COLLECTOR_NAMES = (   # codebase_exploration/seo_signal_collectors/seo_signal_collector_factory.py COLLECTOR_RUN_ORDER
    'code_exploration', 'routes', 'page_inventory', 'keywords', 'sitemap_robots', 'canonicals_redirects',
    'client_diagnostics', 'rendering_strategy', 'performance_web_vitals', 'https_security_headers', 'structured_data',
    'mobile_parity', 'hreflang_i18n', 'shareability_link_assets', 'brand_entity_signals', 'local_business_presence',
    'ai_search_readiness')
ONPAGE_CHECK_NAMES = (   # seo_optimization/seo_check_framework/seo_check_factory.py CHECK_RUN_ORDER
    'intent', 'keyword_plan', 'page_plan', 'media_links', 'advice', 'media_technical', 'accessibility', 'technical',
    'structured_data', 'social_meta', 'fact_check', 'head_hygiene', 'heading_structure', 'content_quality',
    'link_hygiene', 'indexability', 'hreflang_i18n', 'security', 'performance', 'crawlability', 'qa')
OPT_OUT_SENTENCE = "If you'd prefer not to hear from me again, just reply and I won't contact you again."
RESOURCE_OPPORTUNITY_ID, MENTION_OPPORTUNITY_ID = 'opp_resource0001', 'opp_mention00001'
COMMUNITY_OPPORTUNITY_ID, SPAM_OPPORTUNITY_ID = 'opp_community001', 'opp_spam00000001'


@dataclass
class CsvReport:
    """A CSV report held as rows, so a test can change one cell before the file is written."""

    columns: list
    rows: list = field(default_factory=list)      # dicts; a missing column is written as an empty cell


def healthy_report_files():
    """{path under seo_reports/: content} of a run with nothing wrong (new objects on every call)."""
    files = {}
    files.update(exploration_reports())
    files.update(keyword_reports())
    files.update(onpage_reports())
    files.update(offpage_reports())
    return files


# ====================================================================== step 3: exploration
def value_field(value, file, line):
    """One measured value with its edit location: the {value, method, edit, confidence} shape of the site model."""
    if value is None:
        return {'value': None, 'method': 'rendered', 'edit': None, 'confidence': 0.6}
    return {'value': value, 'method': 'rendered', 'confidence': 0.97,
            'edit': {'kind': 'literal', 'file': file, 'line': line, 'col': 4, 'verify': 'grounded', 'scope': 'literal'}}


def site_model_page(page):
    return {
        'id': page['id'], 'url': page['url'], 'route': page['url'], 'template': page['template'], 'kind': 'page',
        'is_dynamic': False, 'instance_status': 'static', 'discovered_by': ['adapter:spa-router', 'sitemap:live'],
        'composition': [], 'lens': 'rendered',
        'rendering': {'raw_html_words': 180, 'rendered_words': 180, 'js_dependent': False, 'method': 'measured'},
        'http': {'http_status': 200, 'final_url': SITE_ORIGIN + page['url'], 'redirect_chain': []},
        'head': {'title': value_field(page['title'], page['template'], 8),
                 'description': value_field('Acme Planner helps small teams plan work.', page['template'], 9),
                 'canonical': value_field(None, page['template'], 0), 'robots': value_field(None, page['template'], 0),
                 'lang': value_field('en', 'index.html', 2), 'viewport': value_field('width=device-width', 'index.html', 5),
                 'og': {}, 'twitter': {}, 'hreflang': [], 'json_ld': []},
        'headings': [{'level': 1, 'text': page['h1'], 'method': 'rendered', 'confidence': 0.9,
                      'edit': {'kind': 'literal', 'file': page['template'], 'line': 14, 'col': 6, 'verify': 'grounded'}}],
        'content': {'main_words': 180,
                    'blocks': [{'tag': 'h1', 'text': page['h1']},
                               {'tag': 'p', 'text': 'Acme Planner keeps tasks, owners and dates in one place.'}]},
        'links': {'out': [], 'in_count': 2, 'click_depth': 1}, 'images': [], 'structured_data': [],
        'limitations': [], 'head_scope': 'per-route'}


def exploration_reports():
    framework = {'primary': 'react-spa', 'family': 'react', 'version': '18.3.1', 'router': 'declared', 'renderer': 'csr'}
    index_rows = [{'id': page['id'], 'url': page['url'], 'file': 'pages/' + page['id'] + '.json',
                   'template': page['template'], 'status': 200, 'title': page['title'], 'title_edit': 'literal',
                   'lcp_ms': 1800, 'instance_status': 'static', 'issues_hint': 1} for page in PAGES]
    coverage = {'urls_total': len(PAGES), 'templates_only': 0, 'measured': len(PAGES), 'source_only': 0}
    files = {
        'site_model/index.json': {'schema': 'seo-site-model/1.0',
                                  'repo': {'snapshot_sha256': 'f' * 64,
                                           'framework': {'name': 'react-spa', 'version': '18.3.1'}},
                                  'coverage': {**coverage, 'gaps_open': 0, 'validation_issues': 0}, 'pages': index_rows},
        'site_model/site.json': {'schema': 'seo-site-model/1.0', 'framework': framework, 'snapshot_sha256': 'f' * 64,
                                 'generated_at': '2026-01-01T09:00:05+00:00',
                                 'serve': {'mode': 'site_url', 'base_url': SITE_ORIGIN}, 'canonical_host': SITE_ORIGIN,
                                 'hosting': {'value': 'vercel', 'method': 'headers'},
                                 'gap_workers': {'status': 'done', 'total': 0, 'resolved': 0, 'unresolved': []},
                                 'validation': {'issue_count': 0, 'issues': []}, 'coverage': coverage, 'limitations': []},
        'repo_context.json': {
            'schema_version': 'repo-context/1.0', 'kind': 'seo-repo-context', 'generated_at': '2026-01-01T09:00:03+00:00',
            'content_mode': 'none', 'repository': {'url': GITHUB_URL, 'name': 'site', 'snapshot_sha256': 'f' * 64},
            'agents': {name: {'signals': {'declared': {'count': 1}}, 'gaps': []} for name in COLLECTOR_NAMES},
            'pages': [{'route': page['url'], 'kind': 'page', 'file': page['template']} for page in PAGES], 'gaps': [],
            'coverage': {'absent': []},
            'summary': {'agents_run': sorted(COLLECTOR_NAMES), 'routes': len(PAGES), 'pages': len(PAGES), 'gaps': 0},
            # written by CodebaseExplorationWorkflow.build_site_model: an absolute path, scrubbed by the bundle step
            'site_model': {'directory': SANDBOX_REPORTS_DIR + '/site_model', 'pages': len(PAGES), 'framework': 'react-spa'}},
        'exploration/manifest.json': {
            'schema': 'seo-exploration/2.0', 'generated_at': '2026-01-01T09:00:05+00:00', 'framework': framework,
            'canonical_host': SITE_ORIGIN,
            'lens': {'mode': 'site_url', 'measured_routes': len(PAGES), 'degraded': False},
            'coverage': {'routes': len(PAGES), 'measured': len(PAGES), 'source_only': 0},
            'validation': {'site_model_issues': 0, 'schema_errors': [], 'ref_errors': []}},
        'exploration/summary.json': {'schema': 'seo-exploration/2.0', 'site': {'framework': 'react-spa', 'routes': len(PAGES)},
                                     'issues': [{'id': 'iss_missing_canonical', 'severity': 'medium', 'scope': 'site',
                                                 'title': 'No page declares a canonical URL.', 'status': 'lead'}]},
        'exploration/routes.json': {'schema': 'seo-exploration/2.0',
                                    'routes': [{'route_id': 'r_' + page['id'][2:], 'url': page['url'],
                                                'template': page['template'], 'kind': 'page', 'render': 'csr',
                                                'head_scope': 'per-route'} for page in PAGES]},
    }
    for page in PAGES:
        files['site_model/pages/' + page['id'] + '.json'] = site_model_page(page)
    return files


# ====================================================================== step 4: keyword research
KEYWORD_CSV_COLUMNS = [
    'page_id', 'page_url', 'keyword', 'kind', 'tail', 'source', 'competitor_url', 'iteration', 'hypothesized_intent',
    'judged_user_intent', 'serp_intent', 'journey_stage', 'search_volume', 'search_volume_ads', 'keyword_difficulty',
    'cpc', 'bid_low', 'bid_high', 'ads_competition', 'ads_competition_level', 'provider_intent', 'trend_direction',
    'seasonal_peak_months', 'top_regions', 'serp_features', 'people_also_ask', 'click_opportunity',
    'serp_authority_share', 'gsc_impressions', 'gsc_position', 'content_alignment', 'factor_relevance', 'factor_volume',
    'composite_score', 'decision', 'final_status', 'mapped_page_url', 'rejection_codes', 'rejection_reasons',
    'filter_stage', 'providers', 'retrieved_at', 'market', 'rationale']
MARKET = {'country': 'US', 'location_code': 2840, 'language_code': 'en', 'language_name': 'English'}


def keyword_rows_of(page):
    """The three CSV rows of one page: its accepted primary, its accepted secondary and one rejected candidate."""
    shared = {'page_id': page['id'], 'page_url': page['url'], 'tail': 'long', 'source': 'llm-seed', 'iteration': 1,
              'keyword_difficulty': 22, 'cpc': 3.4, 'content_alignment': 0.62, 'providers': 'dataforseo',
              'retrieved_at': '2026-01-01T09:00:10+00:00', 'market': 'US/en/2840'}
    accepted = {**shared, 'judged_user_intent': 'commercial', 'journey_stage': 'consideration', 'factor_relevance': 0.9,
                'factor_volume': 0.7, 'composite_score': 71.5, 'decision': 'accept', 'mapped_page_url': page['url']}
    return [
        {**accepted, 'keyword': page['primary'], 'kind': 'primary', 'search_volume': 480, 'final_status': 'primary'},
        {**accepted, 'keyword': page['secondary'], 'kind': 'secondary', 'search_volume': 140, 'final_status': 'secondary'},
        {**shared, 'keyword': 'free ' + page['secondary'], 'kind': 'secondary', 'search_volume': 0, 'factor_volume': 0,
         'decision': 'reject', 'final_status': 'rejected', 'rejection_codes': 'low_volume',
         'rejection_reasons': 'search volume 0 is below the minimum of 10', 'filter_stage': 'gate'}]


def keyword_plan_of(page):
    return {'page_id': page['id'], 'url': page['url'], 'intent': 'commercial', 'journey_stage': 'consideration',
            'primary': page['primary'], 'secondary': [page['secondary']], 'questions': [], 'conversational': [],
            'short_tail': [], 'cluster': {'role': 'standalone', 'pillar_url': None, 'related_urls': []},
            'competitor_urls': ['https://rival.example/planner'], 'content_gaps': [], 'iterations': 1, 'status': 'complete'}


def keyword_record_of(row):
    """One audit record (candidate + evidence + verdict) for a CSV row."""
    provenance = {'provider': 'dataforseo', 'endpoint': 'keywords_data', 'retrieved_at': '2026-01-01T09:00:10+00:00'}
    return {'candidate': {'keyword': row['keyword'], 'page_id': row['page_id'], 'kind': row['kind'], 'source': row['source'],
                          'tail': row['tail'], 'iteration': 1},
            'evidence': {'keyword': row['keyword'], 'errors': [],
                         'metrics': {'search_volume': {'value': row['search_volume'], 'provenance': provenance},
                                     'keyword_difficulty': {'value': row['keyword_difficulty'], 'provenance': provenance}}},
            'verdict': {'keyword': row['keyword'], 'page_id': row['page_id'], 'decision': row['decision'],
                        'composite_score': row.get('composite_score'),
                        'rejection_codes': [row['rejection_codes']] if row.get('rejection_codes') else []},
            'mapped_page_id': row['page_id'] if row['decision'] == 'accept' else None, 'final_status': row['final_status']}


def keyword_reports():
    rows = [row for page in PAGES for row in keyword_rows_of(page)]
    plans = {page['id']: keyword_plan_of(page) for page in PAGES}
    business = {'brand': 'Acme Planner', 'site_type': 'saas', 'offering': 'project planning software for small teams',
                'seed_topics': ['project management', 'sprint planning'], 'competitors': ['rival.example'], 'market': MARKET}
    targets = {'primary': 1, 'secondary': 1, 'question': 0, 'conversational': 0, 'short_tail': 0, 'max_iterations': 4,
               'min_volume': 10, 'max_difficulty': 40}
    summary = {
        'schema': 'keyword-research/1', 'generated_at': '2026-01-01T09:00:12+00:00', 'market': 'US/en/2840',
        'pages': len(PAGES), 'pages_complete': len(PAGES), 'pages_partial': 0, 'pages_failed': 0,
        'pages_by_status': {page['id']: 'complete' for page in PAGES}, 'candidates': len(rows),
        'decisions': {'accept': 2 * len(PAGES), 'reject': len(PAGES)},
        'final_status': {'primary': len(PAGES), 'secondary': len(PAGES), 'rejected': len(PAGES)},
        'rejection_codes': {'low_volume': len(PAGES)}, 'filter_stages': {'used': 2 * len(PAGES), 'gate': len(PAGES)},
        'sources': {'llm-seed': len(rows)}, 'cannibalization': 0, 'providers_available': ['dataforseo'], 'degraded': False,
        'jev_mode': 'jev', 'costs': {}, 'warnings': [], 'generator_failures': 0, 'page_errors': {},
        'stop_reasons': {'quota_met': len(PAGES)}}
    files = {
        'keywords/keyword_map.json': {'schema': 'keyword-research/1', 'market': MARKET, 'business': business,
                                      'generated_at': '2026-01-01T09:00:12+00:00',
                                      'filters': {'targets': targets, 'mapping': {'same_intent_threshold': 0.7}, 'judge': {}},
                                      'pages': plans},
        'keywords/keyword_research.csv': CsvReport(columns=list(KEYWORD_CSV_COLUMNS), rows=rows),
        'keywords/summary.json': summary,
        'keywords/summary.md': '# Keyword research summary\n\n- Market: `US/en/2840`\n'
                               '- Providers: dataforseo  |  Jev mode: jev\n- Pages: 3 (3 complete, 0 partial, 0 failed)\n',
    }
    for page in PAGES:
        files['keywords/pages/' + page['id'] + '.json'] = {
            'schema': 'keyword-research/1', 'page': {'page_id': page['id'], 'url': page['url'], 'title': page['title']},
            'plan': plans[page['id']], 'loop': {'iterations': 1, 'stop_reason': 'quota_met', 'status': 'done', 'error': None},
            'competitors': {'urls': ['https://rival.example/planner'], 'errors': []}, 'cannibalization': [],
            'records': [keyword_record_of(row) for row in keyword_rows_of(page)]}
    return files


# ====================================================================== step 5: on-page + technical proposals
def onpage_change(page, check, field_name, current, value, *, op, change_id, status='proposed', impact='high'):
    """One change proposal in the shape of change_operations.make_change."""
    target = {'file': page['template'], 'line': 8, 'col': 4, 'kind': 'literal', 'scope': 'literal', 'verified': True,
              'key': page['template'] + ':' + field_name}
    return {'id': change_id, 'dedup_key': target['key'], 'check': check, 'field': field_name, 'op': op, 'target': target,
            'current': current, 'value': value, 'framework_hint': None, 'impact': impact, 'effort': 'S',
            'confidence': 0.85, 'depends_on': [], 'conflicts_with': [], 'supersedes': [], 'evidence': {'facts': []},
            'rationale': 'Synthetic proposal for ' + field_name, 'status': status, 'serves': [page['primary']]}


def onpage_changes_of(page):
    """Six proposals whose values respect the stage limits (title 30..60, description 120..160, H1 20..70 chars)."""
    slug = page['id'][2:]
    topic = page['primary'].capitalize()
    title = topic + ' | Acme'
    description = topic + ': Acme Planner keeps tasks, owners and due dates in one plan, so small teams know what to do next.'
    canonical = SITE_ORIGIN + page['url']
    json_ld = {'@context': 'https://schema.org',
               '@graph': [{'@type': 'WebPage', '@id': canonical + '#webpage', 'url': canonical, 'name': title},
                          {'@type': 'Organization', '@id': SITE_ORIGIN + '/#organization', 'name': 'Acme Planner'}]}
    return [
        onpage_change(page, 'page_plan', 'head.title', page['title'], title, op='set_text', change_id='chg_title_' + slug),
        onpage_change(page, 'page_plan', 'head.description', 'Acme Planner helps small teams plan work.', description,
                      op='set_attr', change_id='chg_description_' + slug),
        onpage_change(page, 'page_plan', 'headings.h1', page['h1'], topic + ' with Acme Planner', op='set_text',
                      change_id='chg_h1_' + slug),
        onpage_change(page, 'technical', 'technical.canonical', None, canonical, op='insert_node',
                      change_id='chg_canonical_' + slug),
        onpage_change(page, 'structured_data', 'head.json_ld', None, json_ld, op='insert_node',
                      change_id='chg_json_ld_' + slug, impact='medium'),
        onpage_change(page, 'media_links', 'links.anchor', 'Read more', 'Sprint planning guide', op='set_text',
                      change_id='chg_anchor_' + slug, impact='medium'),
    ]


def onpage_page_record(page):
    changes = onpage_changes_of(page)
    keyword_plan = {'primary': page['primary'], 'secondary': [page['secondary']], 'questions': [], 'conversational': [],
                    'source': 'keyword-research', 'placements_required': ['title', 'h1', 'first_100_words', 'meta_description']}
    return {
        'schema': 'seo-onpage/2.0', 'id': page['id'], 'url': page['url'], 'absolute_url': SITE_ORIGIN + page['url'],
        'template': page['template'], 'lang': 'en', 'run_date': '2026-01-01', 'framework': {'name': 'react-spa'},
        'head_scope': 'per-route', 'framework_hint': 'react-helmet-async', 'hosting': 'vercel',
        'intent': {'primary_query': page['primary'], 'query_source': 'keyword-research', 'intent': 'commercial'},
        'keyword_plan': keyword_plan,
        'keyword_research': {'schema': 'keyword-research/1', 'source': 'seo_reports/keywords/keyword_map.json'},
        'keyword_coverage': {'source': 'keyword-research', 'primary': page['primary']},
        'quality': {'verdict': 'pass', 'reasons': []},
        'checklist': {'title_tag': {'before': False, 'after': True}, 'canonical': {'before': False, 'after': True}},
        'changes': changes, 'changes_more': [], 'advice': [], 'client_inputs': [], 'site_changes': ['chg_robots_txt'],
        'checks': {name: {'status': 'done', 'meta': {}, 'errors': [], 'data': {}} for name in ONPAGE_CHECK_NAMES}}


def onpage_index_row(page, record):
    return {'id': page['id'], 'url': page['url'], 'file': 'pages/' + page['id'] + '.json',
            'expected_html': 'pages/' + page['id'] + '.expected.html', 'primary_query': page['primary'],
            'query_source': 'keyword-research', 'quality': 'pass', 'head_scope': 'per-route',
            'changes': len(record['changes']), 'changes_more': 0, 'advice': 0, 'client_inputs': 0,
            'by_status': {'proposed': len(record['changes'])}, 'by_impact': {'high': 4, 'medium': 2},
            'checks': {name: 'done' for name in ONPAGE_CHECK_NAMES},
            'checklist_after_pass': 2, 'checklist_before_pass': 0, 'checklist_total': 2}


def onpage_reports():
    records = {page['id']: onpage_page_record(page) for page in PAGES}
    robots = {'id': 'chg_robots_txt', 'dedup_key': 'field:site.robots_txt', 'check': 'site', 'field': 'site.robots_txt',
              'op': 'insert_node', 'target': None, 'current': None,
              'value': 'User-agent: *\nAllow: /\n\nSitemap: ' + SITE_ORIGIN + '/sitemap.xml\n', 'impact': 'medium',
              'confidence': 0.9, 'depends_on': [], 'conflicts_with': [], 'supersedes': [], 'status': 'proposed'}
    files = {
        'onpage/index.json': {
            'schema': 'seo-onpage/2.0', 'generated_at': '2026-01-01T09:00:16+00:00',
            # written by the on-page load node: absolute paths, scrubbed by the bundle step
            'source': {'site_model_dir': SANDBOX_REPORTS_DIR + '/site_model', 'schema': 'seo-site-model/1.0',
                       'origin': SITE_ORIGIN, 'keyword_plans_used': len(PAGES),
                       'keyword_map': {'path': SANDBOX_REPORTS_DIR + '/keywords/keyword_map.json',
                                       'schema': 'keyword-research/1'}},
            'model': {'small': 'test/small', 'mid': 'test/mid'},
            'checklist': [{'order': position, 'check': name} for position, name in enumerate(ONPAGE_CHECK_NAMES, start=1)],
            'pages': [onpage_index_row(page, records[page['id']]) for page in PAGES],
            'site_file': 'site.json', 'client_inputs_file': 'client_inputs.json', 'competitors_file': None, 'articles': None},
        'onpage/site.json': {'schema': 'seo-onpage/2.0', 'changes': [robots], 'shared_template_changes': [],
                             'duplicates': {}, 'topic_clusters': [], 'client_inputs': [], 'apply_order': ['chg_robots_txt']},
        'onpage/client_inputs.json': {'schema': 'seo-onpage/2.0', 'inputs': []},
        'onpage/README.md': '# On-page SEO proposals (`seo_reports/onpage/`)\n\nReview, then apply what you approve.\n',
    }
    for page in PAGES:
        files['onpage/pages/' + page['id'] + '.json'] = records[page['id']]
        files['onpage/pages/' + page['id'] + '.expected.html'] = ('<!-- REVIEW AID ONLY - not directly applicable. -->\n<title>'
                                                                 + records[page['id']]['changes'][0]['value'] + '</title>\n')
    return files


# ====================================================================== step 6: off-page
def evidence_item(statement, url):
    return {'id': 'ev_' + hashlib.sha1(statement.encode('utf-8')).hexdigest()[:10], 'source': 'page_fetch', 'kind': 'observed',
            'statement': statement, 'url': url, 'retrieved_at': RUN_TIME, 'data': {}}


def evaluation_of(score, risk_level, findings=()):
    return {'score': score, 'confidence': 0.75 if score is not None else 0.0,
            'factors': [{'name': 'topical_relevance', 'weight': 0.3, 'value': 0.9 if score is not None else None},
                        {'name': 'organic_visibility', 'weight': 0.15, 'value': None}],
            'risk': {'level': risk_level, 'findings': list(findings)}, 'missing_data': ['organic_visibility'],
            'conflicts': [], 'reasons': []}


def outreach_draft(opportunity_id, publisher, route):
    body = ('Hi,\n\nI read your page on ' + publisher + ' and noticed it lists planning resources for small teams. Our sprint '
            'planning guide covers the agenda, the roles and a template readers can copy, and it may be useful next to the '
            'resources you already list: ' + SITE_ORIGIN + '/blog/sprint-planning-guide.\n\nBest,\n[Your name], Acme Planner'
            '\n\n' + OPT_OUT_SENTENCE)
    return {'opportunity_id': opportunity_id, 'channel': 'email', 'contact_route': route,
            'subject': 'A sprint planning guide for your resources page', 'body': body,
            'suggested_resource_url': SITE_ORIGIN + '/blog/sprint-planning-guide', 'suggested_anchor': 'Acme Planner',
            'claims': [], 'rationale': 'The page curates planning resources.', 'writer': 'template',
            'requires_approval': True, 'packet_hash': 'c' * 16, 'content_hash': 'd' * 16}


def opportunity(opportunity_id, opportunity_type, domain, url, action, priority, evaluation, *, draft=None, contact=None):
    return {'id': opportunity_id, 'type': opportunity_type, 'prospect_domain': domain, 'prospect_url': url,
            'title': 'Page on ' + domain, 'rationale': 'Found by the ' + opportunity_type + ' strategy.',
            'evidence': [evidence_item('page ' + url + ' was fetched and inspected', url)], 'sources': [opportunity_type],
            'discovered_at': RUN_TIME, 'details': {}, 'page_signals': {'https': True}, 'provider_metrics': {},
            'evaluation': evaluation,
            'match': {'page_id': GUIDE_PAGE_ID, 'page_url': SITE_ORIGIN + '/blog/sprint-planning-guide', 'similarity': 0.48},
            'action': action, 'action_reasons': ['synthetic'], 'priority': priority, 'contact': contact or {},
            'outreach': draft}


def healthy_opportunities():
    checklist = {'opportunity_id': COMMUNITY_OPPORTUNITY_ID, 'channel': 'manual_task', 'contact_route': 'https://dev.to/',
                 'subject': None, 'body': '1. Read the community rules on self-promotion and links.',
                 'writer': 'checklist', 'requires_approval': True}
    spam_finding = {'code': 'link_selling', 'level': 'critical', 'reason': 'the page sells guest posts'}
    return [
        opportunity(RESOURCE_OPPORTUNITY_ID, 'resource_page', 'devlinks.example', 'https://devlinks.example/resources',
                    'ready_for_outreach', 0.54, evaluation_of(88.0, 'low'),
                    draft=outreach_draft(RESOURCE_OPPORTUNITY_ID, 'devlinks.example', 'editor@devlinks.example'),
                    contact={'channel': 'email', 'route': 'editor@devlinks.example', 'personal_data': False}),
        opportunity(MENTION_OPPORTUNITY_ID, 'unlinked_brand_mention', 'mention.example', 'https://mention.example/post',
                    'ready_for_outreach', 0.61, evaluation_of(84.0, 'low'),
                    draft=outreach_draft(MENTION_OPPORTUNITY_ID, 'mention.example', 'hello@mention.example'),
                    contact={'channel': 'email', 'route': 'hello@mention.example', 'personal_data': False}),
        opportunity(COMMUNITY_OPPORTUNITY_ID, 'community_distribution', 'dev.to', 'https://dev.to/', 'manual_review', 0.1,
                    evaluation_of(None, 'low'), draft=checklist),
        opportunity(SPAM_OPPORTUNITY_ID, 'resource_page', 'spam.example', 'https://spam.example/links', 'rejected', 0.0,
                    evaluation_of(39.0, 'critical', [spam_finding])),
    ]


def ledger_entry(item):
    """The ledger entry OutreachLedger.upsert_opportunity creates for one opportunity (system actor only)."""
    draft = item['outreach']
    is_message = bool(draft) and draft['channel'] != 'manual_task'
    status = 'rejected' if item['action'] == 'rejected' else 'outreach_prepared' if is_message else 'prospect_discovered'
    history = [{'at': RUN_TIME, 'from': None, 'to': 'prospect_discovered', 'actor': 'system',
                'note': 'discovered by ' + item['type']}]
    if status != 'prospect_discovered':
        history.append({'at': RUN_TIME, 'from': 'prospect_discovered', 'to': status, 'actor': 'system', 'note': 'synthetic'})
    return {'id': item['id'], 'status': status, 'first_seen': RUN_TIME, 'last_seen': RUN_TIME, 'history': history,
            'snapshot': {'type': item['type'], 'prospect_domain': item['prospect_domain'], 'prospect_url': item['prospect_url'],
                         'action': item['action'], 'priority': item['priority']},
            'draft': copy.deepcopy(draft), 'approval': None, 'sends': [], 'responses': [], 'placement': None,
            'observations': [], 'consecutive_failed_checks': 0}


def offpage_reports():
    opportunities = healthy_opportunities()
    drafts = [item for item in opportunities if item['outreach'] and item['outreach']['channel'] != 'manual_task']
    schema = 'seo-agents/offpage@1'
    by_status = {'outreach_prepared': 2, 'prospect_discovered': 1, 'rejected': 1}
    summary = {
        'schema': schema, 'generated_at': RUN_TIME,
        'client': {'domain': SITE_DOMAIN, 'brand': 'Acme Planner', 'site_type': 'saas'},
        'data_sources': {'web_search': True, 'dataforseo_backlinks': False, 'public_page_fetch': True},
        'unavailable_sources': {'dataforseo_backlinks': 'DataForSEO credentials not configured'},
        'opportunities': len(opportunities),
        'by_type': {'resource_page': 2, 'unlinked_brand_mention': 1, 'community_distribution': 1},
        'by_action': {'ready_for_outreach': 2, 'manual_review': 1, 'rejected': 1}, 'by_risk': {'low': 3, 'critical': 1},
        'deduplication': {'input': 4, 'output': 4, 'merged': 0}, 'drafts_prepared': len(drafts), 'draft_failures': [],
        # written by the off-page ledger node: an absolute path, scrubbed by the bundle step
        'ledger': {'path': SANDBOX_REPORTS_DIR + '/offpage/ledger.json', 'by_status': by_status, 'changes': {'created': 4}},
        'monitoring_events': 0, 'warnings': [], 'errors': [],
        'approval_required': 'Nothing was sent or submitted. Every outreach draft needs `approve` and `send --confirm`.'}
    csv_columns = ['id', 'type', 'action', 'priority', 'score', 'confidence', 'risk', 'prospect_domain', 'prospect_url',
                   'target_page', 'match_similarity', 'contact_channel', 'draft_writer', 'sources', 'reasons', 'missing_data']
    csv_rows = [{'id': item['id'], 'type': item['type'], 'action': item['action'], 'priority': item['priority'],
                 'score': item['evaluation']['score'], 'risk': item['evaluation']['risk']['level'],
                 'prospect_domain': item['prospect_domain'], 'prospect_url': item['prospect_url']} for item in opportunities]
    files = {
        'offpage/summary.json': summary,
        'offpage/summary.md': '# Off-page SEO summary\n\n> ' + summary['approval_required'] + '\n',
        'offpage/opportunities.json': {'schema': schema, 'opportunities': opportunities},
        'offpage/opportunities.csv': CsvReport(columns=csv_columns, rows=csv_rows),
        'offpage/competitors.json': {'schema': schema, 'competitors': [
            {'domain': 'rival.example', 'kinds': ['search_competitor'], 'evidence': []}]},
        'offpage/discovery.json': {'schema': schema, 'searches': [{'query': 'sprint planning resources', 'results': 2}],
                                   'unavailable': summary['unavailable_sources'], 'errors': []},
        'offpage/monitoring.json': {'schema': schema, 'events': []},
        'offpage/measurement.json': {'schema': schema, 'generated_at': RUN_TIME,
                                     'funnel': {'discovered': 4, 'outreach_prepared': 2, 'outreach_approved': 0,
                                                'outreach_sent': 0}},
        'offpage/ledger.json': {'schema': 'seo-agents/offpage-ledger@1', 'updated_at': RUN_TIME,
                                'suppression': {'domains': [], 'addresses': []},
                                'entries': {item['id']: ledger_entry(item) for item in opportunities}},
    }
    for item in drafts:
        files['offpage/outreach/' + item['id'] + '.json'] = {
            'schema': schema, 'status': 'prepared, requires human approval', **item['outreach'],
            'prospect': item['prospect_url'], 'contact': item['contact'],
            'approve_with': 'python -m seo_agents.off_page_seo approve ' + item['id'] + ' --by "<your name>"'}
    return files
