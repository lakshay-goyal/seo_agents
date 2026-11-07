"""LangGraph nodes of the off-page workflow, one module per node (graph order in off_page_node_factory.py).

    load_target_site_node.py           'load'         TargetSiteProfile, ledger, DiscoveryContext, available sources
    competitor_intelligence_node.py    'competitors'  business / search / link-profile competitors
    discover_opportunities_node.py     'discover'     every discovery strategy, failures isolated
    deduplicate_opportunities_node.py  'deduplicate'  merge duplicates, keep every source's evidence
    evaluate_opportunities_node.py     'evaluate'     inspect prospect pages, credibility score, spam risk
    prioritize_opportunities_node.py   'prioritize'   client page match, action category, priority
    prepare_outreach_node.py           'outreach'     contact routes + approval-gated drafts
    update_ledger_node.py              'ledger'       idempotent ledger upsert + save
    monitor_placements_node.py         'monitor'      live verification of reported / verified placements
    measure_performance_node.py        'measure'      funnel, backlinks, GA4, Search Console
    write_off_page_reports_node.py     'write'        seo_reports/offpage/
    off_page_node_factory.py           OffPageNodeFactory
"""
