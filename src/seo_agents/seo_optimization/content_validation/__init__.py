"""Content policy (numeric limits, priorities) and the validators every generated text must pass.

Files, in reading order:
    content_policy.py           LIMITS and priorities: the single source of truth for lengths and counts
    content_validators.py       ContentValidators: the Tool wrapper over every guard below; a failure raises
                                ValueError with repair feedback
    text_tokenization.py        markup stripping, word tokens, stopwords, shingles, token_jaccard_similar()
    answer_shape_checks.py      require_json_keys(), text_length(), word counts, enums, heading levels
    number_grounding.py         extract_numbers(), require_numbers_grounded(): no number without a source
    keyword_density.py          no_stuffing(), keyword_caps(), entity_cap(), keeps_client_terms()
    keyword_coverage_checks.py  contains_query(), covers_question(), primary_in(), support_ratio()
    link_and_anchor_checks.py   inline links to known site paths, descriptive anchors, allowed inline markup
    content_block_checks.py     typed blocks: BLOCK_TEXTS_READER_BY_TAG + BLOCK_SHAPE_CHECK_BY_TAG, check_block()
"""
