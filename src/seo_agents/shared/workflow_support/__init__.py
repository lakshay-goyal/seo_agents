"""Plumbing shared by every stage: run log lines, LangGraph state reducers, the ordered-rule-chain helper, UTC
timestamps and the on-disk JSON cache.

Files, in reading order:
    step_logger.py               timestamped START/DONE lines and a heartbeat for long steps
    langgraph_state_reducers.py  LangGraph state reducers (merge dicts, keep the smallest crawl depth, merge per-page
                                 results)
    ordered_rule_chain.py        first_matching_rule(): the Chain of Responsibility helper behind every
                                 `*_RULES_IN_PRIORITY_ORDER` tuple (first matching rule wins)
    utc_timestamp.py             utc_now_iso_with_z_suffix() ('...Z', provider provenance) and utc_now_iso_with_offset()
                                 ('...+00:00', keyword trend provenance and the keyword report's generated_at)
    json_file_cache.py           JsonFileCache: on-disk JSON cache with a lifetime (keyword providers, competitor pages)
    report_safe_paths.py         path_for_report(): a file location as it is written inside a report (relative to the
                                 repository, never a machine-local absolute path)
"""
