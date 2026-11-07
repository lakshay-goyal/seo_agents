"""Site-model assembly: the deterministic helpers the attribute and assemble stages call (no model, no LangGraph).

They turn measured + source values into page records, verify and scope every EDIT, and compute the site-wide facts
that site_facts() puts into site.json.

Files in reading order:
    page_assembly.py               best_summary(), merge_measured(), empty_page(), assemble_page(): one page record
    eeat_candidates.py             eeat_candidates(): deterministic E-E-A-T signal candidates per page
    keyword_profile.py             keyword_profile(): lexical uni/bi-gram keyword profile per page
    lighthouse_and_link_checks.py  resolve_field_origin(), run_lighthouse(), site_field_history(), run_link_checks(),
                                   link_state(), same_site()
    performance_budget_evaluation.py  evaluate_budgets(): lab metrics / resource bytes vs budgets (exceeded vs noisy)
    performance_history.py         cross-run history (performance_history.json) and before/after verdicts per page
    web_vitals_site_summary.py     attach_web_vitals_analysis(): budgets + comparison per page, site['web_vitals']
    link_graph.py                  annotate_inbound_links_and_orphans(): internal in-degree per URL and orphan candidates
    attribution_gap_collection.py  collect_gaps(): source-lens ambiguities queued for the LLM gap resolver
    near_duplicate_detection.py    simhash(), near_duplicates(): SimHash clusters of near-duplicate pages
    page_edit_pointers.py          page_edits(): every (pointer, item, value key, edit key) on one page
    edit_verification.py           verify_edit() (EDIT_GROUNDING_RULES_IN_PRIORITY_ORDER), grounding_issue():
                                   grounded | heuristic | failed per EDIT
    site_model_validation.py       validate_model(): field shapes, `verify` on every EDIT, coverage ledger
    edit_scope_annotation.py       annotate_scope() (EDIT_SCOPE_RULES_IN_PRIORITY_ORDER), head_scope_for(): shell | layout | template | data | literal
    hreflang_matrix.py             hreflang_matrix(): hreflang return links and x-default
    hosting_detection.py           detect_hosting(): host from response headers, else from config files
    site_facts_and_planning_index.py  site_facts() -> site.json, planning_index() -> index.json
"""
