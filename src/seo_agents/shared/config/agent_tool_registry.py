"""Which tools every agent and workflow stage is given. Read top to bottom to see who calls what.

TOOL_CLASSES      tool name -> 'module:Class' (every tool is one class; `tool_class(name)` imports it)
AGENT_TOOLS       agent / stage name -> the tool names it uses
LEGACY_EXTRACTOR_TOOLS  the LangChain tools (in prompt order) handed to each legacy LLM category extractor

A test (tests/test_agent_tool_registry.py) checks that every mapped tool resolves to a real class and that every agent
class has an entry here, so this file cannot silently drift from the code.
"""

from __future__ import annotations

from importlib import import_module

CODEBASE_EXPLORATION_PACKAGE = 'seo_agents.codebase_exploration'
KEYWORD_RESEARCH_PACKAGE = 'seo_agents.keyword_research'
OFF_PAGE_PACKAGE = 'seo_agents.off_page_seo'
OFF_PAGE_CLIENTS_PACKAGE = 'seo_agents.external_service_clients.off_page_data_apis'

TOOL_CLASSES = {
    # ---- repository capture and parsing (codebase_exploration/source_code_analysis)
    'repository_snapshot': f'{CODEBASE_EXPLORATION_PACKAGE}.source_code_analysis.repository_snapshot.repository_snapshot:RepositorySnapshotTool',
    'source_index': f'{CODEBASE_EXPLORATION_PACKAGE}.source_code_analysis.repository_snapshot.source_index:SourceIndex',
    'framework_detection': f'{CODEBASE_EXPLORATION_PACKAGE}.source_code_analysis.repository_snapshot.framework_detection:FrameworkDetector',
    'project_profile': f'{CODEBASE_EXPLORATION_PACKAGE}.source_code_analysis.repository_snapshot.project_profile:ProjectProfileTool',
    'element_index': f'{CODEBASE_EXPLORATION_PACKAGE}.source_code_analysis.source_parsing.element_index.element_index_builder:ElementIndexBuilder',
    'source_context': f'{CODEBASE_EXPLORATION_PACKAGE}.deprecated_llm_category_extractors.source_context:SourceContextBuilder',
    'safe_xml_parser': f'{CODEBASE_EXPLORATION_PACKAGE}.source_code_analysis.source_parsing.safe_xml_parser:SafeXmlParser',
    'framework_route_adapters': f'{CODEBASE_EXPLORATION_PACKAGE}.source_code_analysis.route_discovery.framework_route_adapters.framework_route_adapter_factory:FrameworkRouteAdapters',
    'head_recipes': 'seo_agents.shared.config.framework_head_tag_recipes:FrameworkHeadTagRecipeTool',
    'route_discovery': f'{CODEBASE_EXPLORATION_PACKAGE}.source_code_analysis.route_discovery.signal_profile_route_discovery:RouteDiscoveryTool',
    'page_inventory': f'{CODEBASE_EXPLORATION_PACKAGE}.source_code_analysis.page_content.page_inventory:PageInventoryTool',
    'keyword_extraction': f'{CODEBASE_EXPLORATION_PACKAGE}.source_code_analysis.page_content.keyword_extraction:KeywordExtractionTool',
    'asset_probe': f'{CODEBASE_EXPLORATION_PACKAGE}.source_code_analysis.page_content.asset_probe:AssetProbe',
    'signal_profile_runner': f'{CODEBASE_EXPLORATION_PACKAGE}.source_code_analysis.signal_profiles.signal_profile_runner:SignalProfileRunner',
    'http_probe': f'{CODEBASE_EXPLORATION_PACKAGE}.live_site_measurement.http_probe:HttpProbe',
    'initial_response': f'{CODEBASE_EXPLORATION_PACKAGE}.deprecated_llm_category_extractors.initial_response:InitialResponseParser',
    'runtime_observation': f'{CODEBASE_EXPLORATION_PACKAGE}.deprecated_llm_category_extractors.runtime_observer:RuntimeObserver',
    # ---- measurement lenses (codebase_exploration/live_site_measurement)
    'site_builder_and_server': f'{CODEBASE_EXPLORATION_PACKAGE}.live_site_measurement.site_build_and_serve.site_builder_and_server:SiteBuilderAndServer',
    'html_summary': f'{CODEBASE_EXPLORATION_PACKAGE}.live_site_measurement.html_summarizer:HtmlSummarizer',
    'page_renderer': f'{CODEBASE_EXPLORATION_PACKAGE}.live_site_measurement.page_renderer:PageRenderer',
    'lighthouse_audit': f'{CODEBASE_EXPLORATION_PACKAGE}.live_site_measurement.lighthouse_audit:LighthouseAuditor',
    'chrome_ux_report': 'seo_agents.external_service_clients.web_performance_apis.chrome_ux_report_client:ChromeUxReportClient',
    'pagespeed_insights': 'seo_agents.external_service_clients.web_performance_apis.pagespeed_insights_client:PageSpeedInsightsClient',
    'link_checker': f'{CODEBASE_EXPLORATION_PACKAGE}.live_site_measurement.link_checker:LinkChecker',
    # ---- site model building blocks (codebase_exploration/site_model)
    'url_manifest': f'{CODEBASE_EXPLORATION_PACKAGE}.site_model.url_manifest:UrlManifestBuilder',
    'source_lens': f'{CODEBASE_EXPLORATION_PACKAGE}.site_model.source_lens.source_lens:SourceLens',
    'value_attribution': f'{CODEBASE_EXPLORATION_PACKAGE}.site_model.value_attribution.served_value_attributor:ServedValueAttributor',
    'site_model_builder': f'{CODEBASE_EXPLORATION_PACKAGE}.site_model.site_model_builder:SiteModelBuilder',
    # ---- outputs (codebase_exploration/exploration_report_writers)
    'repo_context_writer': f'{CODEBASE_EXPLORATION_PACKAGE}.exploration_report_writers.repo_context_writer:RepoContextWriter',
    'evidence_bundle': f'{CODEBASE_EXPLORATION_PACKAGE}.deprecated_llm_category_extractors.evidence_bundle.evidence_bundle:EvidenceBundleBuilder',
    'exploration_writer': f'{CODEBASE_EXPLORATION_PACKAGE}.exploration_report_writers.exploration_writer:ExplorationWriter',
    'issue_ranking': f'{CODEBASE_EXPLORATION_PACKAGE}.site_model.issue_ranking:IssueRanker',
    # ---- models (external_service_clients/openrouter_llm)
    'chat_model_factory': 'seo_agents.external_service_clients.openrouter_llm.chat_model_factory:ChatModelFactory',
    # ---- on-page + technical SEO stage (seo_optimization)
    'exploration_reports': 'seo_agents.exploration_report_reader.exploration_reports_loader:ExplorationReportsLoader',
    'page_context': 'seo_agents.exploration_report_reader.page_context_builder:PageContextBuilder',
    'content_writer': 'seo_agents.seo_optimization.llm_content_writer.content_writer:ContentWriter',
    'change_operations': 'seo_agents.seo_optimization.change_proposals.change_operations:ChangeOperations',
    'content_validators': 'seo_agents.seo_optimization.content_validation.content_validators:ContentValidators',
    'expected_page_preview_renderer': 'seo_agents.seo_optimization.change_proposals.expected_page_preview_renderer:ExpectedPagePreviewRenderer',
    'site_wide_change_builder': 'seo_agents.seo_optimization.change_proposals.site_wide_change_builder:SiteWideChangeBuilder',
    'onpage_report_writer': 'seo_agents.seo_optimization.optimization_report_output.onpage_report_writer:OnpageReportWriter',
    'onpage_reports_git_publisher': 'seo_agents.seo_optimization.optimization_report_output.onpage_reports_git_publisher:OnpageReportsGitPublisher',
    # ---- new-article generation (seo_optimization/new_article_generation)
    'competitor_fetcher': 'seo_agents.seo_optimization.new_article_generation.competitor_fetcher:CompetitorFetcher',
    'serp_source': 'seo_agents.seo_optimization.new_article_generation.serp_source:SerpSource',
    'duckduckgo_web_search': 'seo_agents.seo_optimization.new_article_generation.duckduckgo_web_search:DuckDuckGoWebSearch',
    'html_content_extractor': 'seo_agents.seo_optimization.new_article_generation.html_content_extractor:HtmlContentExtractor',
    'competitor_pattern_analyzer': 'seo_agents.seo_optimization.new_article_generation.competitor_pattern_analyzer:CompetitorPatternAnalyzer',
    'competitor_research': 'seo_agents.seo_optimization.new_article_generation.competitor_research:CompetitorResearch',
    'article_planner': 'seo_agents.seo_optimization.new_article_generation.article_planner:ArticlePlanner',
    'article_writer': 'seo_agents.seo_optimization.new_article_generation.article_writer:ArticleWriter',
    'article_rules': 'seo_agents.seo_optimization.new_article_generation.article_rules:ArticleRules',
    'article_fact_checker': 'seo_agents.seo_optimization.new_article_generation.article_fact_checker:ArticleFactChecker',
    'article_renderer': 'seo_agents.seo_optimization.new_article_generation.article_renderer:ArticleRenderer',
    'article_generation_pipeline': 'seo_agents.seo_optimization.new_article_generation.article_generation_pipeline:ArticleGenerationPipeline',
    'article_publisher': 'seo_agents.seo_optimization.new_article_generation.article_publisher:ArticlePublisher',
    # ---- keyword research stage (keyword_research)
    'page_brief_selector': f'{KEYWORD_RESEARCH_PACKAGE}.page_brief_selector:PageBriefSelector',
    'keyword_data_aggregator': f'{KEYWORD_RESEARCH_PACKAGE}.keyword_data_collection.keyword_data_aggregator:KeywordDataAggregator',
    'llm_keyword_generator': f'{KEYWORD_RESEARCH_PACKAGE}.keyword_candidate_generation.llm_keyword_generator:LlmKeywordGenerator',
    'jev_keyword_judge': f'{KEYWORD_RESEARCH_PACKAGE}.keyword_evaluation.jev_keyword_judge:JevKeywordJudge',
    'keyword_to_page_assigner': f'{KEYWORD_RESEARCH_PACKAGE}.keyword_page_assignment.keyword_to_page_assigner:KeywordToPageAssigner',
    'keyword_report_writer': f'{KEYWORD_RESEARCH_PACKAGE}.keyword_report_output.keyword_report_writer:KeywordReportWriter',
    # ---- off-page SEO stage (off_page_seo) and its clients (external_service_clients/off_page_data_apis)
    'public_web_page_client': f'{OFF_PAGE_CLIENTS_PACKAGE}.public_web_page_client:PublicWebPageClient',
    'dataforseo_backlinks': f'{OFF_PAGE_CLIENTS_PACKAGE}.dataforseo_backlinks_client:DataForSeoBacklinksClient',
    'dataforseo_web_search': f'{OFF_PAGE_CLIENTS_PACKAGE}.dataforseo_web_search:DataForSeoWebSearch',
    'hunter_domain_search': f'{OFF_PAGE_CLIENTS_PACKAGE}.hunter_domain_search_client:HunterDomainSearchClient',
    'google_analytics_data': f'{OFF_PAGE_CLIENTS_PACKAGE}.google_analytics_data_client:GoogleAnalyticsDataClient',
    'google_search_console': 'seo_agents.external_service_clients.keyword_data_apis.google_search_console_client:GoogleSearchConsoleClient',
    'target_site_profile_builder': f'{OFF_PAGE_PACKAGE}.site_intelligence.target_site_profile_builder:TargetSiteProfileBuilder',
    'competitor_intelligence_collector': f'{OFF_PAGE_PACKAGE}.site_intelligence.competitor_intelligence_collector:CompetitorIntelligenceCollector',
    'opportunity_discovery_strategies': f'{OFF_PAGE_PACKAGE}.opportunity_discovery.opportunity_discovery_strategy_factory:OpportunityDiscoveryStrategyFactory',
    'opportunity_deduplicator': f'{OFF_PAGE_PACKAGE}.opportunity_evaluation.opportunity_deduplicator:OpportunityDeduplicator',
    'publisher_page_inspector': f'{OFF_PAGE_PACKAGE}.publisher_inspection.publisher_page_inspector:PublisherPageInspector',
    'publisher_credibility_evaluator': f'{OFF_PAGE_PACKAGE}.opportunity_evaluation.publisher_credibility_evaluator:PublisherCredibilityEvaluator',
    'spam_risk_assessor': f'{OFF_PAGE_PACKAGE}.opportunity_evaluation.spam_risk_rules:SpamRiskAssessor',
    'opportunity_matcher': f'{OFF_PAGE_PACKAGE}.opportunity_evaluation.opportunity_matcher:OpportunityMatcher',
    'opportunity_prioritizer': f'{OFF_PAGE_PACKAGE}.opportunity_evaluation.opportunity_prioritizer:OpportunityPrioritizer',
    'contact_route_finder': f'{OFF_PAGE_PACKAGE}.outreach_preparation.contact_route_finder:ContactRouteFinder',
    'outreach_draft_preparer': f'{OFF_PAGE_PACKAGE}.outreach_preparation.outreach_draft_preparer:OutreachDraftPreparer',
    'llm_outreach_draft_writer': f'{OFF_PAGE_PACKAGE}.outreach_preparation.llm_outreach_draft_writer:LlmOutreachDraftWriter',
    'template_outreach_draft_writer': f'{OFF_PAGE_PACKAGE}.outreach_preparation.template_outreach_draft_writer:TemplateOutreachDraftWriter',
    'outreach_draft_validator': f'{OFF_PAGE_PACKAGE}.outreach_preparation.outreach_draft_validator:OutreachDraftValidator',
    'outreach_ledger': f'{OFF_PAGE_PACKAGE}.outreach_ledger.outreach_ledger:OutreachLedger',
    'outreach_execution_gate': f'{OFF_PAGE_PACKAGE}.outreach_ledger.outreach_execution_gate:OutreachExecutionGate',
    'backlink_verifier': f'{OFF_PAGE_PACKAGE}.backlink_monitoring.backlink_verifier:BacklinkVerifier',
    'placement_monitor': f'{OFF_PAGE_PACKAGE}.backlink_monitoring.placement_monitor:PlacementMonitor',
    'off_page_performance_reporter': f'{OFF_PAGE_PACKAGE}.performance_measurement.off_page_performance_reporter:OffPagePerformanceReporter',
    'off_page_report_writer': f'{OFF_PAGE_PACKAGE}.off_page_report_output.off_page_report_writer:OffPageReportWriter',
}

AGENT_TOOLS = {
    # ---- codebase exploration: SEO signal collectors, in run order (codebase_exploration/seo_signal_collectors/seo_signal_collector_factory.py)
    'code_exploration': ('signal_profile_runner', 'project_profile'),
    'routes': ('route_discovery', 'signal_profile_runner'),
    'page_inventory': ('page_inventory', 'signal_profile_runner'),
    'keywords': ('keyword_extraction', 'signal_profile_runner'),
    'sitemap_robots': ('signal_profile_runner', 'safe_xml_parser'),
    'canonicals_redirects': ('signal_profile_runner',),
    'client_diagnostics': ('signal_profile_runner',),
    'rendering_strategy': ('signal_profile_runner',),
    'performance_web_vitals': ('signal_profile_runner',),
    'https_security_headers': ('signal_profile_runner',),
    'structured_data': ('signal_profile_runner',),
    'mobile_parity': ('signal_profile_runner',),
    'hreflang_i18n': ('signal_profile_runner',),
    'shareability_link_assets': ('signal_profile_runner',),
    'brand_entity_signals': ('signal_profile_runner',),
    'local_business_presence': ('signal_profile_runner',),
    'ai_search_readiness': ('signal_profile_runner',),

    # ---- codebase exploration: whole-workflow steps
    'codebase_exploration.repository_snapshot': ('repository_snapshot', 'source_index'),
    'codebase_exploration.repo_context': ('repo_context_writer',),
    'codebase_exploration.site_model': ('site_model_builder',),
    'codebase_exploration.deprecated_llm_category_extractors': ('source_context', 'element_index'),

    # ---- site model workflow stages (codebase_exploration/site_model/site_model_stages/, wired in site_model_workflow.py)
    'site_model.acquire': ('repository_snapshot', 'framework_detection', 'element_index', 'route_discovery',
                'framework_route_adapters'),
    'site_model.build_serve': ('site_builder_and_server', 'url_manifest', 'page_renderer'),
    'site_model.url_manifest': ('url_manifest',),
    'site_model.measure_page': ('page_renderer', 'url_manifest'),
    'site_model.discover': (),
    'site_model.attribute': ('url_manifest', 'source_lens', 'value_attribution', 'lighthouse_audit', 'chrome_ux_report',
                             'pagespeed_insights', 'link_checker'),
    'site_model.gap_worker': ('chat_model_factory',),
    'site_model.assemble': ('site_model_builder', 'exploration_writer'),

    # ---- gap workers (one model call per task, no tools: a self-contained packet in, JSON out)
    'gap_worker.attribute-value': ('chat_model_factory',),
    'gap_worker.explain-computed': ('chat_model_factory',),
    'gap_worker.topic-intent': ('chat_model_factory',),
    'gap_worker.eeat-classify': ('chat_model_factory',),
    'gap_worker.enumerate-instances': ('chat_model_factory',),
    'gap_worker.route-adapter': ('chat_model_factory',),

    # ---- legacy LLM category extractors (see LEGACY_EXTRACTOR_TOOLS for the LangChain tools)
    'legacy_extractor': ('chat_model_factory', 'repository_snapshot', 'source_context', 'element_index'),
    'legacy_extractor.evidence': ('evidence_bundle', 'runtime_observation'),

    # ---- on-page + technical SEO workflow (seo_optimization/seo_optimization_workflow.py), in execution order
    'onpage.load': ('exploration_reports', 'page_context'),
    'onpage.competitors': ('competitor_research', 'competitor_fetcher', 'serp_source', 'duckduckgo_web_search', 'html_content_extractor',
                           'competitor_pattern_analyzer'),
    'onpage.intent': ('content_writer', 'content_validators'),
    'onpage.keyword_plan': ('content_validators',),
    'onpage.page_plan': ('content_writer', 'content_validators', 'change_operations'),
    'onpage.media_links': ('content_writer', 'content_validators', 'change_operations'),
    'onpage.advice': ('content_writer', 'change_operations'),
    'onpage.media_technical': ('change_operations',),
    'onpage.accessibility': ('change_operations',),
    'onpage.technical': ('change_operations',),
    'onpage.structured_data': ('change_operations',),
    'onpage.social_meta': ('change_operations',),
    'onpage.fact_check': ('content_validators', 'change_operations'),
    'onpage.head_hygiene': ('change_operations',),
    'onpage.heading_structure': ('change_operations',),
    'onpage.content_quality': ('change_operations',),
    'onpage.link_hygiene': ('change_operations',),
    'onpage.indexability': ('change_operations',),
    'onpage.hreflang_i18n': ('change_operations',),
    'onpage.security': ('change_operations',),
    'onpage.performance': ('change_operations',),
    'onpage.crawlability': ('change_operations',),
    'onpage.qa': ('change_operations', 'expected_page_preview_renderer'),
    'onpage.site': ('site_wide_change_builder',),
    'onpage.articles': ('article_generation_pipeline', 'article_planner', 'competitor_research', 'article_writer', 'content_writer',
                        'article_rules', 'article_fact_checker', 'article_renderer'),
    'onpage.write': ('onpage_report_writer',),
    # explicit, human-run apply step (not a workflow node): approved articles -> static-Markdown blog in the client app
    'onpage.publish_articles': ('article_publisher',),

    # ---- keyword research workflow (keyword_research/keyword_research_workflow.py), in execution order
    'keyword_research.load': ('page_brief_selector', 'exploration_reports', 'page_context', 'keyword_data_aggregator',
                              'jev_keyword_judge'),
    'keyword_research.business_profile': ('llm_keyword_generator',),
    'keyword_research.competitor_discovery': ('keyword_data_aggregator',),
    'keyword_research.research_loop': ('keyword_data_aggregator', 'llm_keyword_generator', 'jev_keyword_judge'),
    'keyword_research.map': ('keyword_to_page_assigner', 'jev_keyword_judge'),
    'keyword_research.write': ('keyword_report_writer',),
    # per-page loop subgraph run by research_loop: generate -> expand -> enrich -> judge -> (generate | finish)
    'keyword_research.page_loop.generate': ('llm_keyword_generator',),
    'keyword_research.page_loop.expand': ('keyword_data_aggregator',),
    'keyword_research.page_loop.enrich': ('keyword_data_aggregator',),
    'keyword_research.page_loop.judge': ('jev_keyword_judge',),
    'keyword_research.page_loop.finish': (),

    # ---- off-page SEO workflow (off_page_seo/off_page_seo_workflow.py), in execution order. Human-only actions
    # (approve, send, respond, placement) are CLI subcommands, never workflow nodes.
    'offpage.load': ('target_site_profile_builder', 'exploration_reports', 'outreach_ledger'),
    'offpage.competitors': ('competitor_intelligence_collector', 'dataforseo_web_search', 'duckduckgo_web_search',
                            'dataforseo_backlinks'),
    'offpage.discover': ('opportunity_discovery_strategies', 'public_web_page_client', 'dataforseo_web_search',
                         'duckduckgo_web_search', 'dataforseo_backlinks'),
    'offpage.deduplicate': ('opportunity_deduplicator',),
    'offpage.evaluate': ('publisher_page_inspector', 'public_web_page_client', 'publisher_credibility_evaluator',
                         'spam_risk_assessor'),
    'offpage.prioritize': ('opportunity_matcher', 'opportunity_prioritizer'),
    'offpage.outreach': ('outreach_draft_preparer', 'contact_route_finder', 'hunter_domain_search',
                         'llm_outreach_draft_writer', 'template_outreach_draft_writer', 'outreach_draft_validator'),
    'offpage.ledger': ('outreach_ledger',),
    'offpage.monitor': ('placement_monitor', 'backlink_verifier', 'public_web_page_client', 'outreach_ledger'),
    'offpage.measure': ('off_page_performance_reporter', 'google_search_console', 'google_analytics_data'),
    'offpage.write': ('off_page_report_writer',),
    # explicit, human-run step (CLI `send --confirm`): approval, opt-out, cooldown and follow-up rules
    'offpage.send': ('outreach_execution_gate', 'outreach_ledger'),
}

# LangChain tools given to every legacy LLM category extractor, in the order the model sees them.
# Draft tools exist only when a draft buffer is passed; prior-report tools only when earlier reports exist.
LEGACY_EXTRACTOR_TOOLS = (
    'read', 'grep', 'symbols', 'find_definition', 'resolve_import', 'query_index', 'list_files', 'list_routes',
    'write_file', 'edit_file', 'test_script',            # draft extractor.py (only with a draft buffer)
    'read_source', 'read_sources', 'search_source', 'search_sources', 'query_context', 'read_context_record',
    'read_index_record',
    'query_prior_report', 'read_prior_report',           # only when prior reports are handed over
)
LEGACY_EXTRACTOR_DRAFT_TOOLS = ('write_file', 'edit_file', 'test_script')
LEGACY_EXTRACTOR_HANDOFF_TOOLS = ('query_prior_report', 'read_prior_report')


def tools_for(agent):
    """Tool names mapped to an agent / stage ('' tuple when it uses none)."""
    return AGENT_TOOLS.get(agent, ())


def tool_class(name):
    """Import and return the class registered for a tool name."""
    module, _, attribute = TOOL_CLASSES[name].partition(':')
    return getattr(import_module(module), attribute)
