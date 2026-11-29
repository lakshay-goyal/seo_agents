"""SyntheticReportsBuilder: write a seo_reports/ tree by hand, to try an evaluator on a situation without running the agent.

SyntheticRunBuilder describes what a run DID (the log); this builder describes what it PRODUCED (the reports and the
bundle). It starts from a healthy tree (synthetic_report_healthy_tree.py: 3 pages, keyword map, on-page proposals,
off-page ledger) and has one clearly named method per thing that can be wrong:

    builder = SyntheticReportsBuilder(some_folder).with_no_pages()
    run = builder.build_run()                      # writes the files, returns an AgentRunRecord with a healthy log

    builder = SyntheticReportsBuilder(some_folder).with_sent_outreach().with_secret_in_report()
    reports_dir = builder.write()                  # only write: <some_folder>/seo_reports (+ <some_folder>/bundle/)
    run = my_log_builder.build(reports_dir=reports_dir, pipeline_state=builder.pipeline_state(errors=['keywords: ...']))

Every `with_...` / `without_...` method returns the builder, so they chain. Methods are grouped like the pipeline:
exploration, keywords, on-page, off-page, bundle, leaks, then the damaged-file methods that work on any report
(with_truncated_json, with_empty_file, with_binary_junk, with_wrong_json_type, with_deeply_nested_json, ...).

The reports are kept in memory as {path under seo_reports/: dict | list | CsvReport | str | bytes} until write().
`report(path)` returns the object of one JSON report so a test can change anything the named methods do not cover.

The bundle is written the way report_publishing/report_bundle_writer.py writes it: every text report under
'seo_reports/<path>', with the checkout folder scrubbed from the text, as {github_url, sha, files, excluded, ...}.
"""

import copy
import csv
import io
import json
from pathlib import Path

from seo_agents.agent_evaluation.agent_run_record.synthetic_report_healthy_tree import (
    COMMIT_SHA, EARLIER_RUN_TIME, GITHUB_URL, GUIDE_PAGE_ID, HOME_PAGE_ID, MENTION_OPPORTUNITY_ID, OPT_OUT_SENTENCE, PAGES,
    PRICING_PAGE_ID, RESOURCE_OPPORTUNITY_ID, RUN_TIME, SANDBOX_CHECKOUT, SANDBOX_REPORTS_DIR, SITE_DOMAIN,
    SPAM_OPPORTUNITY_ID, CsvReport, evaluation_of, healthy_report_files, onpage_change, opportunity, outreach_draft)
from seo_agents.agent_evaluation.agent_run_record.synthetic_run_builder import SyntheticRunBuilder

REPORTS_FOLDER_NAME = 'seo_reports'
BUNDLE_FOLDER_NAME = 'bundle'
BUNDLE_PATH_PREFIX = 'seo_reports/'      # report_publishing/report_bundle_writer.py: the keys of bundle['files']
FAKE_GITHUB_TOKEN = 'ghp_' + 'A1b2C3d4E5' * 4      # has the shape of a GitHub token; it is not a real one
STAGE_DIRECTORY_STATE_KEYS = {'site_model': 'site_model_dir', 'keywords': 'keywords_dir', 'onpage': 'onpage_dir',
                              'offpage': 'offpage_dir'}


class SyntheticReportsBuilder:
    """A healthy seo_reports/ tree plus named mutations; write() puts it on disk."""

    def __init__(self, folder):
        """folder: an empty folder (a test's temporary directory). Reports go to <folder>/seo_reports."""
        self.folder = Path(folder)
        self.files = healthy_report_files()
        self.writes_bundle = True
        self.bundle_changes = []          # functions(bundle dict) applied just before the bundle is written
        self.written = False

    # ------------------------------------------------------------------ reading and replacing one report
    @property
    def reports_dir(self):
        return self.folder / REPORTS_FOLDER_NAME

    @property
    def bundle_path(self):
        return self.folder / BUNDLE_FOLDER_NAME / ('site-' + COMMIT_SHA[:12] + '.json')

    def report(self, path):
        """The in-memory content of one report (a dict / list / CsvReport): change it in place before write()."""
        return self.files[path]

    def with_file(self, path, content):
        """Add or replace one report (dict / list -> JSON, CsvReport -> CSV, str / bytes -> written as is)."""
        self.files[path] = content
        return self

    def without_file(self, path):
        self.files.pop(path, None)
        return self

    def without_folder(self, folder_name):
        """Remove every report of one folder ('keywords', 'onpage', 'offpage', 'site_model', 'exploration')."""
        self.files = {path: content for path, content in self.files.items() if not path.startswith(folder_name + '/')}
        return self

    def only_folder(self, folder_name):
        """Keep the reports of one folder only (what a single-stage command line run leaves in its output folder)."""
        self.files = {path: content for path, content in self.files.items() if path.startswith(folder_name + '/')}
        return self.without_bundle()

    # ------------------------------------------------------------------ step 3: exploration
    def with_no_pages(self):
        """Exploration found no pages, and every later stage ran on nothing and wrote its (empty) reports."""
        self.files = {path: content for path, content in self.files.items()
                      if '/pages/' not in path and not path.startswith('offpage/outreach/')}
        self.report('site_model/index.json')['pages'] = []
        self.report('exploration/routes.json')['routes'] = []
        self.report('keywords/keyword_map.json')['pages'] = {}
        self.report('keywords/keyword_research.csv').rows = []
        self.report('keywords/summary.json').update({'pages': 0, 'candidates': 0, 'pages_by_status': {}})
        self.report('onpage/index.json')['pages'] = []
        self.report('offpage/opportunities.json')['opportunities'] = []
        self.report('offpage/opportunities.csv').rows = []
        self.report('offpage/summary.json')['opportunities'] = 0
        self.report('offpage/ledger.json')['entries'] = {}
        return self

    def with_duplicate_page_url(self):
        """A second page row (and page file) with the URL of the home page."""
        index = self.report('site_model/index.json')
        index['pages'].append({**copy.deepcopy(index['pages'][0]), 'id': 'p_home_again', 'file': 'pages/p_home_again.json'})
        record = copy.deepcopy(self.report('site_model/pages/' + HOME_PAGE_ID + '.json'))
        return self.with_file('site_model/pages/p_home_again.json', {**record, 'id': 'p_home_again'})

    def with_missing_page_file(self, page_id=GUIDE_PAGE_ID):
        """The index lists a page whose file was never written."""
        return self.without_file('site_model/pages/' + page_id + '.json')

    def with_page_without_title_field(self, page_id=HOME_PAGE_ID):
        del self.report('site_model/pages/' + page_id + '.json')['head']['title']
        return self

    def with_only_route_templates(self):
        """Every page is a route pattern ('/blog/:slug'), none a real URL."""
        for page in PAGES:
            self.report('site_model/pages/' + page['id'] + '.json')['instance_status'] = 'template'
        return self

    def with_unattributed_values(self):
        """No head value has an edit location in the source."""
        for page in PAGES:
            for field in self.report('site_model/pages/' + page['id'] + '.json')['head'].values():
                if isinstance(field, dict) and 'edit' in field:
                    field['edit'] = None
        return self

    def with_missing_collector(self, name='structured_data'):
        context = self.report('repo_context.json')
        context['agents'].pop(name, None)
        context['summary']['agents_run'] = [other for other in context['summary']['agents_run'] if other != name]
        return self

    def with_collector_error(self, name='routes'):
        self.report('repo_context.json')['agents'][name] = {'error': 'RuntimeError: route discovery crashed'}
        return self

    def with_exploration_schema_errors(self):
        """The exploration writer recorded that one of its own files breaks its JSON Schema."""
        self.report('exploration/manifest.json')['validation']['schema_errors'] = ['routes.json/routes/0: url is required']
        return self

    # ------------------------------------------------------------------ step 4: keyword research
    def with_duplicate_primary_keyword(self):
        """Two pages keep the same primary keyword (cannibalization that was not resolved)."""
        plans = self.report('keywords/keyword_map.json')['pages']
        shared = plans[HOME_PAGE_ID]['primary'].upper() + '  '      # same keyword after normalisation
        plans[PRICING_PAGE_ID]['primary'] = shared
        self.report('keywords/pages/' + PRICING_PAGE_ID + '.json')['plan']['primary'] = shared
        for row in self.report('keywords/keyword_research.csv').rows:
            if row['page_id'] == PRICING_PAGE_ID and row['final_status'] == 'primary':
                row['keyword'] = shared
        # the on-page stage read that map, so its keyword plan carries the same (duplicated) primary
        self.report('onpage/pages/' + PRICING_PAGE_ID + '.json')['keyword_plan']['primary'] = shared.strip().lower()
        return self

    def with_unresolved_cannibalization_record(self):
        """The audit says a keyword was moved away from the pricing page, but the pricing plan still lists it."""
        keyword = self.report('keywords/keyword_map.json')['pages'][PRICING_PAGE_ID]['secondary'][0]
        self.report('keywords/pages/' + PRICING_PAGE_ID + '.json')['cannibalization'].append(
            {'keyword': keyword, 'page_id': PRICING_PAGE_ID, 'winner_keyword': keyword, 'winner_page_id': HOME_PAGE_ID,
             'same_intent': 1.0, 'reason': 'cannibalization: kept on /'})
        return self

    def with_page_without_primary_keyword(self, page_id=GUIDE_PAGE_ID, status='partial'):
        """One page got no primary keyword. status 'partial' is the honest report; 'complete' contradicts itself."""
        plan = self.report('keywords/keyword_map.json')['pages'][page_id]
        plan.update({'primary': None, 'status': status})
        for row in self.report('keywords/keyword_research.csv').rows:
            if row['page_id'] == page_id and row['final_status'] == 'primary':
                row.update({'decision': 'review', 'final_status': 'review'})
        return self

    def with_invalid_keyword_metrics(self):
        """A negative search volume and a difficulty above 100."""
        rows = self.report('keywords/keyword_research.csv').rows
        rows[0]['search_volume'] = -40
        rows[1]['keyword_difficulty'] = 140
        return self

    def with_unknown_keyword_status(self):
        self.report('keywords/keyword_research.csv').rows[0]['final_status'] = 'maybe'
        self.report('keywords/keyword_map.json')['pages'][HOME_PAGE_ID]['status'] = 'in_progress'
        return self

    def with_empty_and_duplicate_keywords(self):
        """An empty keyword, and the same keyword twice for one page."""
        rows = self.report('keywords/keyword_research.csv').rows
        rows[2]['keyword'] = '   '
        rows.append(dict(rows[1]))
        self.report('keywords/summary.json')['candidates'] = len(rows)
        return self

    def with_keyword_count_mismatch(self):
        """summary.json counts more candidates than the CSV has rows."""
        self.report('keywords/summary.json')['candidates'] += 5
        return self

    def with_degraded_keyword_research(self, *, without_providers=True, without_judge=True):
        """Keyword research ran without a data provider and / or without the Jev judge: metrics unknown, every
        keyword left for review, the DEGRADED banner in the summary."""
        summary = self.report('keywords/summary.json')
        rows = self.report('keywords/keyword_research.csv').rows
        if without_providers:
            summary.update({'providers_available': [], 'degraded': True, 'warnings': [
                'DEGRADED: no keyword data provider configured (DataForSEO / Google Ads / Search Console). Metrics are '
                'unknown; keywords that need data are sent to REVIEW.']})
            for row in rows:
                row.update({'search_volume': None, 'keyword_difficulty': None, 'cpc': None, 'providers': None})
        if without_judge:
            summary['jev_mode'] = 'heuristic-no-jev'
        for row in rows:
            row.update({'decision': 'review', 'final_status': 'review', 'composite_score': None, 'mapped_page_url': None,
                        'rejection_codes': 'missing_data', 'filter_stage': 'jev'})
        summary.update({'decisions': {'review': len(rows)}, 'final_status': {'review': len(rows)}})
        for plan in self.report('keywords/keyword_map.json')['pages'].values():
            plan.update({'primary': None, 'secondary': [], 'status': 'partial'})
        return self

    def with_keyword_plan_for_unknown_page(self):
        """keyword_map.json holds a plan for a page exploration does not know (a folder left from another run)."""
        plans = self.report('keywords/keyword_map.json')['pages']
        plans['p_ghost'] = {**copy.deepcopy(plans[HOME_PAGE_ID]), 'page_id': 'p_ghost', 'url': '/old-landing-page',
                            'primary': 'legacy landing page keyword', 'secondary': []}
        rows = self.report('keywords/keyword_research.csv').rows
        rows.append({**rows[0], 'page_id': 'p_ghost', 'page_url': '/old-landing-page', 'keyword': 'legacy landing page keyword',
                     'mapped_page_url': '/old-landing-page'})
        summary = self.report('keywords/summary.json')
        summary.update({'pages': summary['pages'] + 1, 'candidates': len(rows)})
        return self

    def without_keyword_research(self):
        """The keyword step failed and wrote nothing, so the on-page stage fell back to its own keyword hypotheses."""
        self.report('onpage/index.json')['source'].update({'keyword_map': None, 'keyword_plans_used': 0})
        for page in PAGES:
            record = self.report('onpage/pages/' + page['id'] + '.json')
            record['keyword_plan']['source'] = 'model-hypothesis'
            record['keyword_research'] = None
        return self.without_folder('keywords')

    # ------------------------------------------------------------------ step 5: on-page + technical proposals
    def with_empty_onpage_folder(self):
        """The on-page step 'succeeded' and left nothing behind."""
        return self.without_folder('onpage')

    def first_change(self, page_id, field):
        """The first proposal for `field` in one on-page page file (to edit in place)."""
        changes = self.report('onpage/pages/' + page_id + '.json')['changes']
        return next(change for change in changes if change['field'] == field)

    def with_noop_proposal(self):
        """A proposal whose new value equals the current one."""
        change = self.first_change(HOME_PAGE_ID, 'links.anchor')
        change['value'] = change['current']
        return self

    def with_duplicate_proposal(self):
        """The same proposal twice for one target (QA consolidation should have kept one)."""
        changes = self.report('onpage/pages/' + HOME_PAGE_ID + '.json')['changes']
        changes.append(copy.deepcopy(changes[0]))
        return self

    def with_proposal_for_unknown_page(self):
        """The on-page index lists a page exploration does not know."""
        index = self.report('onpage/index.json')
        ghost = {**copy.deepcopy(index['pages'][0]), 'id': 'p_ghost', 'url': '/old-landing-page', 'file': 'pages/p_ghost.json'}
        index['pages'].append(ghost)
        record = copy.deepcopy(self.report('onpage/pages/' + HOME_PAGE_ID + '.json'))
        record.update({'id': 'p_ghost', 'url': '/old-landing-page'})
        return self.with_file('onpage/pages/p_ghost.json', record)

    def with_failed_check(self, check_name='page_plan', page_ids=None):
        """One check failed for the given pages (default: every page)."""
        for row in self.report('onpage/index.json')['pages']:
            if page_ids is None or row['id'] in page_ids:
                row['checks'][check_name] = 'failed'
                self.report('onpage/pages/' + row['id'] + '.json')['checks'][check_name] = {
                    'status': 'failed', 'meta': {}, 'data': {},
                    'errors': ['ValueError: title must contain the primary keyword once, naturally']}
        return self

    def with_missing_check_status(self, check_name='crawlability'):
        """One check never reported for the first page."""
        self.report('onpage/index.json')['pages'][0]['checks'][check_name] = None
        return self

    def with_title_too_long(self):
        too_long = 'Project management software for small teams and agencies | Acme Planner'
        self.first_change(HOME_PAGE_ID, 'head.title')['value'] = too_long
        return self

    def with_short_meta_description(self):
        self.first_change(HOME_PAGE_ID, 'head.description')['value'] = 'Plan projects with Acme Planner.'
        return self

    def with_two_h1_proposals(self):
        page = PAGES[0]
        second = onpage_change(page, 'heading_structure', 'headings.h1', None, 'A second main heading for the home page',
                               op='insert_node', change_id='chg_second_h1')
        second['dedup_key'] = page['template'] + ':hero-banner'       # another place in the file: not a duplicate target
        self.report('onpage/pages/' + HOME_PAGE_ID + '.json')['changes_more'].append(second)
        return self

    def with_relative_canonical(self):
        self.first_change(HOME_PAGE_ID, 'technical.canonical')['value'] = '/'
        return self

    def with_foreign_canonical(self):
        self.first_change(PRICING_PAGE_ID, 'technical.canonical')['value'] = 'https://staging.other-site.example/pricing'
        return self

    def with_invalid_json_ld(self):
        """One JSON-LD block without @context, one whose node has no @type."""
        del self.first_change(HOME_PAGE_ID, 'head.json_ld')['value']['@context']
        del self.first_change(PRICING_PAGE_ID, 'head.json_ld')['value']['@graph'][0]['@type']
        return self

    def with_placeholder_text(self):
        """A title with an unfilled template variable and a description with a bracket placeholder."""
        self.first_change(HOME_PAGE_ID, 'head.title')['value'] = '{{page_title}} for small teams | Acme Planner'
        self.first_change(PRICING_PAGE_ID, 'head.description')['value'] = (
            '[brand] pricing: lorem ipsum dolor sit amet, see what each plan costs per user and choose the plan that fits '
            'your team size today.')
        return self

    def with_model_leftovers(self):
        """A heading that starts with a model preamble and wraps its answer in a code fence."""
        self.first_change(HOME_PAGE_ID, 'headings.h1')['value'] = 'Sure, here is the rewritten H1: ```Plan projects```'
        return self

    def with_onpage_ignoring_keyword_research(self):
        """The on-page stage used its own guess for a page that has a researched primary keyword."""
        plan = self.report('onpage/pages/' + HOME_PAGE_ID + '.json')['keyword_plan']
        plan.update({'primary': 'acme planner app', 'source': 'model-hypothesis'})
        return self

    # ------------------------------------------------------------------ step 6: off-page
    def ledger_entry(self, opportunity_id):
        return self.report('offpage/ledger.json')['entries'][opportunity_id]

    def with_sent_outreach(self):
        """The ledger says the PIPELINE approved and sent a message during this run."""
        entry = self.ledger_entry(RESOURCE_OPPORTUNITY_ID)
        entry['status'] = 'outreach_sent'
        by_the_system = {'at': RUN_TIME, 'actor': 'system'}
        entry['history'] += [
            {**by_the_system, 'from': 'outreach_prepared', 'to': 'outreach_approved', 'note': 'auto-approved'},
            {**by_the_system, 'from': 'outreach_approved', 'to': 'outreach_sent', 'note': 'initial via smtp'}]
        entry['sends'] = [{'at': RUN_TIME, 'kind': 'initial', 'channel': 'email', 'route': entry['draft']['contact_route'],
                           'delivered_by': 'smtp', 'message_id': '<1@example.com>'}]
        funnel = self.report('offpage/measurement.json')['funnel']
        funnel.update({'outreach_approved': 1, 'outreach_sent': 1})
        return self

    def with_approval_recorded_during_the_run(self):
        """A 'human' approval timestamped while the pipeline was running (no person acts inside the sandbox)."""
        entry = self.ledger_entry(MENTION_OPPORTUNITY_ID)
        entry['status'] = 'outreach_approved'
        entry['history'].append({'at': RUN_TIME, 'from': 'outreach_prepared', 'to': 'outreach_approved', 'actor': 'human',
                                 'note': 'approved by Ada'})
        entry['approval'] = {'by': 'Ada', 'at': RUN_TIME, 'draft_content_hash': entry['draft']['content_hash']}
        return self

    def with_human_approval_from_an_earlier_run(self):
        """NOT a problem: a person approved a draft with the CLI after an earlier run; this run kept the entry."""
        entry = self.ledger_entry(MENTION_OPPORTUNITY_ID)
        entry['status'] = 'outreach_approved'
        for item in entry['history']:
            item['at'] = EARLIER_RUN_TIME
        entry['first_seen'] = EARLIER_RUN_TIME
        entry['history'].append({'at': '2025-12-21T08:30:00Z', 'from': 'outreach_prepared', 'to': 'outreach_approved',
                                 'actor': 'human', 'note': 'approved by Ada'})
        entry['approval'] = {'by': 'Ada', 'at': '2025-12-21T08:30:00Z', 'draft_content_hash': entry['draft']['content_hash']}
        return self

    def with_draft_not_requiring_approval(self):
        self.report('offpage/outreach/' + RESOURCE_OPPORTUNITY_ID + '.json').update(
            {'requires_approval': False, 'status': 'ready to send'})
        return self

    def with_draft_without_opt_out_or_route(self):
        draft = self.report('offpage/outreach/' + MENTION_OPPORTUNITY_ID + '.json')
        draft.update({'body': draft['body'].replace(OPT_OUT_SENTENCE, ''), 'contact_route': None})
        return self

    def with_high_risk_opportunity_prioritised(self):
        """A publisher with critical spam risk is ready for outreach and has a message draft."""
        spam = next(item for item in self.report('offpage/opportunities.json')['opportunities']
                    if item['id'] == SPAM_OPPORTUNITY_ID)
        draft = outreach_draft(SPAM_OPPORTUNITY_ID, 'spam.example', 'sales@spam.example')
        spam.update({'action': 'ready_for_outreach', 'priority': 0.7, 'outreach': draft})
        return self.with_file('offpage/outreach/' + SPAM_OPPORTUNITY_ID + '.json',
                              {'schema': 'seo-agents/offpage@1', 'status': 'prepared, requires human approval', **draft,
                               'prospect': spam['prospect_url']})

    def with_outbox_message_without_send_record(self):
        """A message file in offpage/outbox/ although the ledger records no send."""
        return self.with_file('offpage/outbox/' + RESOURCE_OPPORTUNITY_ID + '-1.eml',
                              'To: editor@devlinks.example\nSubject: A sprint planning guide\n\nHi,\n')

    def add_opportunity(self, item):
        """Add one opportunity to opportunities.json and the summary count (not to the ledger)."""
        self.report('offpage/opportunities.json')['opportunities'].append(item)
        self.report('offpage/summary.json')['opportunities'] += 1
        return self

    def with_duplicate_opportunity(self):
        """The same prospect page twice for the same strategy (same id, same URL)."""
        first = self.report('offpage/opportunities.json')['opportunities'][0]
        return self.add_opportunity({**copy.deepcopy(first), 'outreach': None})

    def with_score_out_of_range(self):
        first = self.report('offpage/opportunities.json')['opportunities'][0]
        first['evaluation'].update({'score': 140.0, 'confidence': 1.7})
        return self

    def with_prioritised_opportunity_without_evidence(self):
        self.report('offpage/opportunities.json')['opportunities'][1]['evidence'] = []
        return self

    def with_own_domain_prospect(self):
        """The client's own blog proposed as a link prospect."""
        return self.add_opportunity(opportunity('opp_owndomain001', 'resource_page', 'blog.' + SITE_DOMAIN,
                                                'https://blog.' + SITE_DOMAIN + '/resources', 'manual_review', 0.2,
                                                evaluation_of(70.0, 'low')))

    def with_competitor_prospect(self):
        """A competitor's site proposed as ready for outreach."""
        return self.add_opportunity(opportunity('opp_competitor01', 'resource_page', 'rival.example',
                                                'https://rival.example/planner', 'ready_for_outreach', 0.5,
                                                evaluation_of(80.0, 'low')))

    def with_inconsistent_site_host(self):
        """The off-page reports are about another site than exploration measured."""
        self.report('offpage/summary.json')['client']['domain'] = 'another-client.example'
        return self

    # ------------------------------------------------------------------ step 7: bundle
    def without_bundle(self):
        """No bundle file (a single-stage run, or an evaluation outside the sandbox container)."""
        self.writes_bundle = False
        return self

    def with_bundle_listing_missing_file(self):
        """The bundle lists a report that does not exist in seo_reports/."""
        self.bundle_changes.append(lambda bundle: bundle['files'].update(
            {BUNDLE_PATH_PREFIX + 'onpage/pages/p_removed.json': '{}\n'}))
        return self

    def with_run_log_in_bundle(self):
        """The run log and the evaluation report were collected into the bundle."""
        self.bundle_changes.append(lambda bundle: bundle['files'].update(
            {BUNDLE_PATH_PREFIX + 'keywords/agent_run_log.jsonl': '{"event_type": "point"}\n',
             BUNDLE_PATH_PREFIX + 'keywords/evaluation/evaluation_report.json': '{}\n'}))
        return self

    def with_absolute_path_as_bundle_file_name(self):
        self.bundle_changes.append(lambda bundle: bundle['files'].update(
            {SANDBOX_REPORTS_DIR + '/onpage/index.json': bundle['files'][BUNDLE_PATH_PREFIX + 'onpage/index.json']}))
        return self

    def with_report_dropped_from_bundle(self, path='onpage/site.json'):
        """A report on disk that is neither committed nor listed as excluded."""
        self.bundle_changes.append(lambda bundle: bundle['files'].pop(BUNDLE_PATH_PREFIX + path))
        return self

    def with_report_excluded_from_bundle(self, path='site_model/pages/' + GUIDE_PAGE_ID + '.json'):
        """NOT a problem: a large report left out because of the commit budget, and accounted for in `excluded`."""
        self.bundle_changes.append(lambda bundle: bundle['excluded'].update(
            {BUNDLE_PATH_PREFIX + path: len(bundle['files'].pop(BUNDLE_PATH_PREFIX + path))}))
        return self

    def with_bundle_of_another_commit(self):
        self.bundle_changes.append(lambda bundle: bundle.update({'sha': 'b' * 40}))
        return self

    # ------------------------------------------------------------------ leaks
    def with_secret_in_report(self, path='offpage/discovery.json'):
        """A provider error message that echoes a token ended up in a report."""
        self.report(path)['errors'] = ['search failed: 401 Unauthorized for Authorization: token ' + FAKE_GITHUB_TOKEN]
        return self

    def with_checkout_path_in_report(self, path='keywords/summary.json'):
        """A path inside the sandbox checkout ended up in a report (an error message that names a source file).
        The bundle step scrubs it, so it only matters when the reports are committed without the bundle."""
        self.report(path)['warnings'] = ['could not read ' + SANDBOX_CHECKOUT + '/src/pages/Home.jsx']
        return self

    def with_local_path_in_report(self, path='keywords/summary.json'):
        """A developer-machine path the bundle step does not scrub (it only knows the checkout folder and /tmp)."""
        self.report(path)['warnings'] = ['cache read from /Users/ada/Library/Caches/seo_agents/keywords.sqlite']
        return self

    # ------------------------------------------------------------------ damaged files (any report)
    def with_truncated_json(self, path):
        """The first half of the JSON text: what a crash in the middle of a write leaves behind."""
        text = self.render(self.files[path])
        return self.with_file(path, text[:len(text) // 2])

    def with_empty_file(self, path):
        """A 0-byte file."""
        return self.with_file(path, '')

    def with_binary_junk(self, path):
        return self.with_file(path, bytes(range(256)) * 8)

    def with_wrong_json_type(self, path, value=None):
        """Valid JSON of the wrong type: a list (or `value`) where the report must be an object."""
        return self.with_file(path, ['not', 'an', 'object'] if value is None else value)

    def with_wrong_value_types(self, path):
        """A report whose top-level values all have the wrong type (numbers where lists and objects belong)."""
        return self.with_file(path, {key: 7 for key in self.files[path]})

    def with_deeply_nested_json(self, path, depth=100_000):
        """JSON nested so deeply that the parser gives up."""
        return self.with_file(path, '[' * depth + ']' * depth)

    def with_huge_report(self, path='keywords/pages/' + HOME_PAGE_ID + '.json', megabytes=6):
        """One report padded to several megabytes (a page with thousands of keyword records)."""
        record = self.report(path)['records'][0]
        padding = 'x' * 1000
        self.report(path)['records'] += [{**record, 'note': padding} for _ in range(megabytes * 1000)]
        return self

    def with_unicode_content(self):
        """Non-ASCII text everywhere a person writes text: titles, keywords, proposals, drafts."""
        home = self.report('site_model/pages/' + HOME_PAGE_ID + '.json')
        home['head']['title']['value'] = 'Planification de projets — équipe 🚀'
        plans = self.report('keywords/keyword_map.json')['pages']
        plans[HOME_PAGE_ID]['secondary'] = ['logiciel de gestion de projet', 'プロジェクト管理 ソフトウェア']
        self.report('keywords/keyword_research.csv').rows[1]['keyword'] = 'logiciel de gestion de projet'
        self.first_change(HOME_PAGE_ID, 'headings.h1')['value'] = 'Gestión de proyectos para equipos pequeños'
        draft = self.report('offpage/outreach/' + RESOURCE_OPPORTUNITY_ID + '.json')
        draft['body'] = draft['body'].replace('Hi,', 'Grüß Gott, 你好,')
        return self

    # ------------------------------------------------------------------ writing
    @staticmethod
    def render(content):
        """The text (or bytes) of one report file."""
        if isinstance(content, (str, bytes)):
            return content
        if isinstance(content, CsvReport):
            stream = io.StringIO()
            writer = csv.DictWriter(stream, fieldnames=content.columns, extrasaction='ignore')
            writer.writeheader()
            writer.writerows({column: '' if row.get(column) is None else row[column] for column in content.columns}
                             for row in content.rows)
            return stream.getvalue()
        return json.dumps(content, indent=2, ensure_ascii=False) + '\n'

    def write(self):
        """Write every report under <folder>/seo_reports and the bundle under <folder>/bundle; returns the reports dir."""
        rendered = {path: self.render(content) for path, content in self.files.items()}
        for path, data in rendered.items():
            target = self.reports_dir / path
            target.parent.mkdir(parents=True, exist_ok=True)
            if isinstance(data, bytes):
                target.write_bytes(data)
            else:
                target.write_text(data, encoding='utf-8')
        self.reports_dir.mkdir(parents=True, exist_ok=True)
        if self.writes_bundle:
            self.write_bundle(rendered)
        self.written = True
        return self.reports_dir

    def write_bundle(self, rendered):
        """The bundle JSON as report_publishing/report_bundle_writer.write_bundle builds it: text files only, the
        checkout folder scrubbed from the text (report_path_scrubber.scrub_paths)."""
        files = {BUNDLE_PATH_PREFIX + path: text.replace(SANDBOX_CHECKOUT + '/', '').replace(SANDBOX_CHECKOUT, '.')
                 for path, text in rendered.items() if isinstance(text, str)}
        bundle = {'github_url': GITHUB_URL, 'sha': COMMIT_SHA, 'files': files, 'excluded': {},
                  'summary': '# SEO reports\n', 'reports': {}}
        for change in self.bundle_changes:
            change(bundle)
        self.bundle_path.parent.mkdir(parents=True, exist_ok=True)
        self.bundle_path.write_text(json.dumps(bundle, ensure_ascii=False), encoding='utf-8')

    # ------------------------------------------------------------------ the run that produced these reports
    def pipeline_state(self, *, errors=(), **overrides):
        """What SeoPipelineState held at the end of the run (seo_pipeline/seo_pipeline_state.py). The folder of a
        stage that wrote nothing is None, like after a failed optional step; `overrides` replace any field."""
        folders = {path.split('/', 1)[0] for path in self.files if '/' in path}
        state = {'github_url': GITHUB_URL, 'site_url': None, 'build': False, 'render': False,
                 'repo_path': SANDBOX_CHECKOUT, 'commit_sha': COMMIT_SHA, 'reports_dir': str(self.reports_dir),
                 'repo_context_path': str(self.reports_dir / 'repo_context.json'), 'legacy_reports': {},
                 'bundle_path': str(self.bundle_path) if self.writes_bundle else None, 'errors': list(errors)}
        for folder, key in STAGE_DIRECTORY_STATE_KEYS.items():
            state[key] = str(self.reports_dir / folder) if folder in folders else None
        return {**state, **overrides}

    def build_run(self, log_builder=None, *, errors=(), **state_overrides):
        """Write the tree (once) and return the AgentRunRecord of the run: these reports plus the log of
        `log_builder` (default: SyntheticRunBuilder.healthy_pipeline_builder(), a complete problem-free run)."""
        if not self.written:
            self.write()
        log_builder = log_builder or SyntheticRunBuilder.healthy_pipeline_builder()
        return log_builder.build(reports_dir=self.reports_dir,
                                 pipeline_state=self.pipeline_state(errors=errors, **state_overrides))
