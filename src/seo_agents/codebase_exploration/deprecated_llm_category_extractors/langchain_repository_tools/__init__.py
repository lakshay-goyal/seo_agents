"""DEPRECATED, opt-in: byte-bounded, recoverable model views (LangChain tools) over complete in-memory evidence.

Used only by the deprecated LLM category extractors (and evidence_bundle/). Files in reading order:
    tool_output_budget.py    OUTPUT_BYTES, encoded_size(), page_records(), text_chunk(): byte-bounded answers
    model_regex_safety.py    safe_compile(), timed_search(): model-supplied regex without catastrophic backtracking
    repository_summary.py    repository_summary(): the compact snapshot overview given to the model up front
    repository_toolset.py    RepositoryToolset: shared per-run state + the LangChain tools (read, grep, symbols, query_index, ...)
"""
