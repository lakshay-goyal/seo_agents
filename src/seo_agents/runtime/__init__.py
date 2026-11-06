"""LangGraph workflow plumbing shared by every stage: run log lines + state reducers.

    step_logger.py     timestamped START/DONE lines and a heartbeat for long steps
    state_reducers.py  LangGraph state reducers (merge dicts, keep the smallest crawl depth, merge per-page results)
"""
