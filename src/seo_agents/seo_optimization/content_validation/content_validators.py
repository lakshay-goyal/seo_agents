"""ContentValidators: the Tool wrapper over every deterministic guard a generated text must pass.

The guards live in one module per concern (this class only exposes them under one Tool name):
    text_tokenization.py          markup stripping, word tokens, stopwords, similarity
    answer_shape_checks.py        required keys, lengths, word counts, enums, heading levels
    number_grounding.py           every number must come from the page facts
    keyword_density.py            stuffing, entity repetition, the client's own terms
    keyword_coverage_checks.py    query / question coverage, fact support ratio
    link_and_anchor_checks.py     inline links and anchors
    content_block_checks.py       typed content blocks (texts + shape)
A failure raises ValueError with repair feedback.
"""

from __future__ import annotations

from seo_agents.seo_optimization.content_validation import (answer_shape_checks, content_block_checks,
                                                            keyword_coverage_checks, keyword_density,
                                                            link_and_anchor_checks, number_grounding, text_tokenization)


class ContentValidators:
    """Tool: validators every generated text must pass (grounding, length, stuffing, links, entity cap, client terms)."""

    strip_markup = staticmethod(text_tokenization.strip_markup)
    lowercase_words_without_markup = staticmethod(text_tokenization.lowercase_words_without_markup)
    lowercase_ascii_words_without_markup = staticmethod(text_tokenization.lowercase_ascii_words_without_markup)
    require_json_keys = staticmethod(answer_shape_checks.require_json_keys)
    text_length = staticmethod(answer_shape_checks.text_length)
    check_word_count_in_range = staticmethod(answer_shape_checks.check_word_count_in_range)
    string_list = staticmethod(answer_shape_checks.string_list)
    one_of = staticmethod(answer_shape_checks.one_of)
    phrase_count = staticmethod(keyword_density.phrase_count)
    density = staticmethod(keyword_density.density)
    no_stuffing = staticmethod(keyword_density.no_stuffing)
    extract_numbers = staticmethod(number_grounding.extract_numbers)
    spelled_numbers = staticmethod(number_grounding.spelled_numbers)
    corpus_numbers = staticmethod(number_grounding.corpus_numbers)
    ungrounded_numbers = staticmethod(number_grounding.ungrounded_numbers)
    require_numbers_grounded = staticmethod(number_grounding.require_numbers_grounded)
    inline_links = staticmethod(link_and_anchor_checks.inline_links)
    check_anchor = staticmethod(link_and_anchor_checks.check_anchor)
    check_inline_links_and_markup = staticmethod(link_and_anchor_checks.check_inline_links_and_markup)
    block_texts = staticmethod(content_block_checks.block_texts)
    check_block = staticmethod(content_block_checks.check_block)
    heading_hierarchy = staticmethod(answer_shape_checks.heading_hierarchy)
    entity_count = staticmethod(keyword_density.entity_count)
    entity_cap = staticmethod(keyword_density.entity_cap)
    keeps_client_terms = staticmethod(keyword_density.keeps_client_terms)
    token_jaccard_similar = staticmethod(text_tokenization.token_jaccard_similar)
    content_tokens = staticmethod(text_tokenization.content_tokens)
    contains_query = staticmethod(keyword_coverage_checks.contains_query)
    covers_question = staticmethod(keyword_coverage_checks.covers_question)
    primary_in = staticmethod(keyword_coverage_checks.primary_in)
    keyword_caps = staticmethod(keyword_density.keyword_caps)
    support_ratio = staticmethod(keyword_coverage_checks.support_ratio)
