"""Where every report lives under seo_reports/ and the fixed vocabularies of each report (statuses, limits, names).

The stages own these values. agent_evaluation/ must not import a stage package (docs/architecture/dependency-rules.md),
so each value is REPEATED here with a comment naming the stage module that defines the original. When a stage renames
a file or adds a status, this is the one module of the report-output evaluators to update, and the comment says where
to look. Paths are relative to seo_reports/ (what AgentRunRecord.read_report_json expects).
"""

# ---------------------------------------------------------------------- step 3: exploration
# codebase_exploration/exploration_report_writers/site_model_writer.py (write_model)
SITE_MODEL_FOLDER = 'site_model'
SITE_MODEL_INDEX = 'site_model/index.json'
SITE_MODEL_SITE = 'site_model/site.json'
# codebase_exploration/codebase_exploration_workflow.py (DEFAULT_OUTPUT)
REPO_CONTEXT = 'repo_context.json'
# codebase_exploration/exploration_report_writers/exploration_writer.py (write_exploration)
EXPLORATION_FOLDER = 'exploration'
EXPLORATION_MANIFEST = 'exploration/manifest.json'
EXPLORATION_PLANNER_FILES = ('exploration/manifest.json', 'exploration/summary.json', 'exploration/routes.json')
# codebase_exploration/seo_signal_collectors/seo_signal_collector_factory.py (COLLECTOR_RUN_ORDER)
SEO_SIGNAL_COLLECTOR_NAMES = (
    'code_exploration', 'routes', 'page_inventory', 'keywords', 'sitemap_robots', 'canonicals_redirects',
    'client_diagnostics', 'rendering_strategy', 'performance_web_vitals', 'https_security_headers', 'structured_data',
    'mobile_parity', 'hreflang_i18n', 'shareability_link_assets', 'brand_entity_signals', 'local_business_presence',
    'ai_search_readiness')
# codebase_exploration/site_model/site_model_assembly/page_assembly.py (empty_page: the head fields of a page record)
ATTRIBUTED_HEAD_FIELDS = ('title', 'description', 'canonical', 'robots', 'lang', 'viewport')

# ---------------------------------------------------------------------- step 4: keyword research
# keyword_research/keyword_report_output/keyword_report_writer.py (KeywordReportWriter.write)
KEYWORDS_FOLDER = 'keywords'
KEYWORD_MAP = 'keywords/keyword_map.json'
KEYWORD_CSV = 'keywords/keyword_research.csv'
KEYWORD_SUMMARY = 'keywords/summary.json'
KEYWORD_PAGE_AUDITS_GLOB = 'keywords/pages/*.json'
# keyword_research/keyword_domain_models.py
KEYWORD_RESEARCH_SCHEMA_VERSION = 'keyword-research/1'                       # KEYWORD_RESEARCH_SCHEMA_VERSION
KEYWORD_PLAN_STATUSES = ('complete', 'partial', 'failed')                    # PageKeywordPlan.status
KEYWORD_PLAN_SLOTS = ('secondary', 'questions', 'conversational', 'short_tail')   # PageKeywordPlan list fields
KEYWORD_INTENTS = ('informational', 'commercial', 'transactional', 'navigational', 'local')   # Intent
KEYWORD_DECISIONS = ('accept', 'reject', 'review')                           # Decision
# KeywordRecord.final_status + 'unevaluated' (keyword_page_assignment/keyword_record_accessors.py final_status)
KEYWORD_FINAL_STATUSES = ('primary', 'secondary', 'question', 'conversational', 'short_tail', 'review', 'rejected',
                          'unevaluated')
# keyword_research/keyword_evaluation/jev_keyword_judge.py (HEURISTIC_MODE): the judge ran without TYPESAFE_API_KEY
JEV_HEURISTIC_MODE = 'heuristic-no-jev'
# Valid range of each numeric CSV column (KeywordEvidence docstring in keyword_domain_models.py; None = no bound).
KEYWORD_METRIC_RANGES = {
    'search_volume': (0, None), 'search_volume_ads': (0, None), 'keyword_difficulty': (0, 100), 'cpc': (0, None),
    'bid_low': (0, None), 'bid_high': (0, None), 'ads_competition': (0, 1), 'click_opportunity': (0, 1),
    'serp_authority_share': (0, 1), 'gsc_impressions': (0, None), 'gsc_position': (0, None),
    'content_alignment': (0, 1), 'composite_score': (0, 100)}
KEYWORD_FACTOR_COLUMN_PREFIX = 'factor_'     # one column per judge factor, each normalised 0..1
KEYWORD_FACTOR_RANGE = (0, 1)
# docs/architecture/execution-flow.md section 5: the credentials whose absence makes keyword research run degraded
KEYWORD_PROVIDER_CREDENTIALS = 'DATAFORSEO_LOGIN + DATAFORSEO_PASSWORD, GOOGLE_ADS_* or GSC_*'
JEV_JUDGE_CREDENTIAL = 'TYPESAFE_API_KEY'

# ---------------------------------------------------------------------- step 5: on-page + technical proposals
# seo_optimization/optimization_report_output/onpage_report_writer.py (write_outputs)
ONPAGE_FOLDER = 'onpage'
ONPAGE_INDEX = 'onpage/index.json'
ONPAGE_SITE = 'onpage/site.json'
ONPAGE_PAGE_FILES_GLOB = 'onpage/pages/*.json'
# seo_optimization/seo_check_framework/seo_check_factory.py (CHECK_RUN_ORDER)
ONPAGE_CHECK_RUN_ORDER = (
    'intent', 'keyword_plan', 'page_plan', 'media_links', 'advice', 'media_technical', 'accessibility', 'technical',
    'structured_data', 'social_meta', 'fact_check', 'head_hygiene', 'heading_structure', 'content_quality',
    'link_hygiene', 'indexability', 'hreflang_i18n', 'security', 'performance', 'crawlability', 'qa')
ONPAGE_QA_CHECK_NAME = 'qa'                      # QaConsolidationCheck.name: builds the final change lists
# seo_optimization/seo_optimization_workflow.py (the check_result(...) calls of the check node): one check on one page
ONPAGE_CHECK_STATUSES = ('done', 'skipped', 'failed')
# seo_optimization/change_proposals/change_operations.py (module docstring)
ONPAGE_CHANGE_OPERATIONS = ('set_text', 'set_attr', 'set_json', 'insert_node', 'remove', 'platform_config')
ONPAGE_CHANGE_STATUSES = ('proposed', 'blocked', 'needs_input')
ONPAGE_VALUE_REPLACING_OPERATIONS = ('set_text', 'set_attr', 'set_json')   # ops where current == value changes nothing
# seo_optimization/content_validation/content_policy.py (PAGE_CONTENT_LIMITS): (shortest, longest) in characters
TITLE_CHARS = (30, 60)
DESCRIPTION_CHARS = (120, 160)
H1_CHARS = (20, 70)
# Change field names: seo_optimization/change_proposals/change_field_meanings.py (CHANGE_FIELD_MEANINGS)
FIELD_TITLE = 'head.title'
FIELD_DESCRIPTION = 'head.description'
FIELD_H1 = 'headings.h1'
FIELD_CANONICAL = 'technical.canonical'
FIELD_JSON_LD = 'head.json_ld'
# Fields whose value is text a visitor or a search engine reads (placeholder / leftover scan).
READER_FACING_FIELD_PREFIXES = ('head.title', 'head.description', 'headings.', 'content.', 'images.alt', 'links.anchor',
                                'head.og', 'head.twitter', 'head.social')
# The owner-supplied-fact marker the checks write on purpose ('[VERIFY: publication date]'): not a placeholder leak.
OWNER_INPUT_MARKER = '[VERIFY:'
# seo_optimization/seo_check_framework/page_context.py (RESEARCHED): keyword_plan.source of a page whose
# keywords came from keyword_map.json (a page without a researched primary gets 'model-hypothesis' instead)
KEYWORD_SOURCE_RESEARCH = 'keyword-research'

# ---------------------------------------------------------------------- step 6: off-page
# off_page_seo/off_page_report_output/off_page_report_writer.py (OffPageReportWriter.write)
OFFPAGE_FOLDER = 'offpage'
OFFPAGE_SUMMARY = 'offpage/summary.json'
OFFPAGE_OPPORTUNITIES = 'offpage/opportunities.json'
OFFPAGE_COMPETITORS = 'offpage/competitors.json'
OFFPAGE_OUTREACH_DRAFTS_GLOB = 'offpage/outreach/*.json'
OUTREACH_DRAFT_FILE_STATUS = 'prepared, requires human approval'
# off_page_seo/outreach_ledger/outreach_ledger.py (default ledger path, LEDGER_SCHEMA)
OFFPAGE_LEDGER = 'offpage/ledger.json'
# off_page_seo/outreach_ledger/outreach_senders.py (OutboxFileOutreachSender: '<entry id>-<n>.eml')
OFFPAGE_OUTBOX_GLOB = 'offpage/outbox/*.eml'
# off_page_seo/off_page_domain_models.py (OutreachStatus)
OUTREACH_STATUSES = ('prospect_discovered', 'outreach_prepared', 'outreach_approved', 'outreach_sent',
                     'response_received', 'placement_reported', 'placement_verified', 'placement_changed',
                     'placement_lost', 'rejected', 'opted_out', 'closed')
# off_page_seo/outreach_ledger/outreach_status_transitions.py (ALLOWED_TRANSITIONS): only a person may move an entry
# INTO these statuses; the pipeline ('system') never can.
HUMAN_ONLY_OUTREACH_STATUSES = ('outreach_approved', 'outreach_sent', 'response_received', 'opted_out')
OUTREACH_STATUSES_REQUIRING_APPROVAL_RECORD = ('outreach_approved', 'outreach_sent')
LEDGER_ACTOR_HUMAN = 'human'                     # outreach_status_transitions.HUMAN
MANUAL_TASK_CHANNEL = 'manual_task'              # OutreachDraft.channel of a checklist (never a message)
# off_page_seo/outreach_preparation/outreach_packet_builder.py (OPT_OUT_SENTENCE; validator rule R7 requires it)
OPT_OUT_SENTENCE = "If you'd prefer not to hear from me again, just reply and I won't contact you again."
# off_page_seo/off_page_domain_models.py (RiskLevel, ActionCategory)
RISK_LEVELS = ('low', 'medium', 'high', 'critical')
RISK_LEVELS_NEVER_OUTREACH_READY = ('high', 'critical')   # opportunity_prioritizer.py: high -> manual_review,
RISK_LEVEL_ALWAYS_REJECTED = 'critical'                   # critical -> rejected, whatever the score
ACTION_READY_FOR_OUTREACH = 'ready_for_outreach'
ACTION_REJECTED = 'rejected'
ACTION_CATEGORIES = ('ready_for_outreach', 'requires_content_improvement', 'requires_new_content_research',
                     'requires_additional_verification', 'manual_review', 'rejected')
OPPORTUNITY_SCORE_RANGE = (0, 100)               # CredibilityEvaluation.score
UNIT_RANGE = (0, 1)                              # confidence, factor values, match similarity

# ---------------------------------------------------------------------- step 7: bundle
# report_publishing/report_bundle_writer.py (report_files: every bundled path starts with this prefix)
BUNDLE_PATH_PREFIX = 'seo_reports/'
BUNDLED_REPORT_FOLDERS = (SITE_MODEL_FOLDER, EXPLORATION_FOLDER, KEYWORDS_FOLDER, ONPAGE_FOLDER, OFFPAGE_FOLDER)
# Files that describe the RUN, not the site: they must never be committed to the client repository.
# shared/observability/agent_run_log_sinks.py (RUN_LOG_FILE_NAME), agent_run_record_loader.py (RUN_MANIFEST_FILE_NAME),
# evaluation_report_output/evaluation_report_writer.py (REPORT_JSON_FILE_NAME, REPORT_MARKDOWN_FILE_NAME)
RUN_ARTIFACT_FILE_NAMES = ('agent_run_log.jsonl', 'run_manifest.json', 'evaluation_report.json', 'evaluation_report.md')
RUN_ARTIFACT_FOLDER_NAME = 'evaluation'

# ---------------------------------------------------------------------- pipeline steps that write each folder
STEP_EXPLORE = 'explore'
STEP_KEYWORDS = 'keywords'
STEP_ONPAGE = 'onpage'
STEP_OFFPAGE = 'offpage'
STEP_BUNDLE = 'bundle'
