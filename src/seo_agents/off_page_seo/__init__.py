"""Step 6 of the pipeline: off-page SEO. Discover legitimate link opportunities, judge them transparently, prepare
approval-gated outreach, verify real placements and measure outcomes -> seo_reports/offpage/.

Files and folders, in reading order (README.md explains the SEO behind each one):
    off_page_domain_models.py      the vocabulary: Evidence, Opportunity, scores, risk, actions, outreach, ledger statuses
    off_page_seo_workflow.py       OffPageSeoWorkflow: load -> competitors -> discover -> deduplicate -> evaluate ->
                                   prioritize -> outreach -> ledger -> monitor -> measure -> write (one step method
                                   per graph node, wired in steps_in_graph_order())
    off_page_seo_state.py          state keys + node names
    off_page_seo_settings.py       weights, thresholds, budgets (SEO_OFFPAGE_*)
    off_page_component_factory.py  builds clients (page fetch, search, backlinks, Hunter, GSC, GA4, model writer)
    site_intelligence/             TargetSiteProfileBuilder, CompetitorIntelligenceCollector
    opportunity_discovery/         DiscoveryContext + 9 strategies + OpportunityDiscoveryStrategyFactory
    publisher_inspection/          HTML parsing, publisher page signals, PublisherPageInspector
    opportunity_evaluation/        dedup, topical relevance, credibility factors, spam-risk rules, matcher, prioritizer
    outreach_preparation/          contact routes, evidence packet, template / model writers, validator, preparer
    outreach_ledger/               OutreachLedger, status transitions, execution gate, senders
    backlink_monitoring/           BacklinkVerifier, PlacementMonitor
    performance_measurement/       OffPagePerformanceReporter
    off_page_report_output/        OffPageReportWriter
    __main__.py                    CLI: run | monitor | list | show | approve | reject | send | mark-sent | respond | placement
"""
